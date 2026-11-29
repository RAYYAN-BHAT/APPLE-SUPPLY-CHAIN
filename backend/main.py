import hashlib
import hmac
import logging
import os
import secrets
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from psycopg.rows import dict_row
from starlette.requests import Request


load_dotenv(Path(__file__).with_name(".env"))
DATABASE_URL = os.getenv("DATABASE_URL")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Apple Supply Chain API",
    version="1.0.0",
    description=(
        "Manage apple farmers, orchards, packed box batches, mandi dispatches, "
        "payments, and expenses. Interactive documentation is available at /docs."
    ),
)
SESSIONS: dict[str, tuple[int, float]] = {}
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"


def verify_password(password_hash: str, password: str) -> bool:
    try:
        scheme, salt, expected = password_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 600_000
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def get_current_user(request: Request):
    token = request.cookies.get("apple_supply_session")
    session = SESSIONS.get(token or "")
    if session is None or session[1] < time.time():
        SESSIONS.pop(token or "", None)
        raise HTTPException(status_code=401, detail="Please sign in.")
    user_id = session[0]
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.user_id, u.farmer_id, u.email, u.role, u.created_at, f.district_id
                FROM users u
                LEFT JOIN farmer f ON f.farmer_id = u.farmer_id
                WHERE u.user_id = %s;
                """,
                (user_id,),
            )
            user = cur.fetchone()
    if user is None:
        SESSIONS.pop(token or "", None)
        raise HTTPException(status_code=401, detail="This account is no longer available.")
    return user


def require_owner(user: dict):
    if user["farmer_id"] is not None:
        raise HTTPException(status_code=403, detail="This action is for owner accounts.")


def farmer_scope(user: dict) -> int | None:
    return user["farmer_id"]


def ensure_farmer_owns(cur, user: dict, table: str, id_column: str, record_id: int):
    farmer_id = farmer_scope(user)
    if farmer_id is None:
        return
    cur.execute(
        f"SELECT 1 FROM {table} WHERE {id_column} = %s AND farmer_id = %s;",
        (record_id, farmer_id),
    )
    if cur.fetchone() is None:
        raise HTTPException(status_code=404, detail="Record not found for this farmer.")


api = APIRouter(dependencies=[Depends(get_current_user)])
auth = APIRouter(tags=["authentication"])


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=1, max_length=128)


class FarmerSignupInput(BaseModel):
    farmer_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    phone_no: Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
    village: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    district_id: int = Field(gt=0)
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=6,
            max_length=100,
            pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        ),
    ]
    password: str = Field(min_length=8, max_length=128)


@auth.get("/auth/districts", summary="List districts available during farmer sign-up")
def signup_districts():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT district_id, district_name FROM districts ORDER BY district_name;")
            return cur.fetchall()


@auth.post("/auth/signup", status_code=201, summary="Create a farmer profile and sign-in account")
def signup_farmer(profile: FarmerSignupInput):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", profile.password.encode("utf-8"), salt.encode("utf-8"), 600_000
    )
    password_hash = "pbkdf2_sha256" + "$" + salt + "$" + digest.hex()

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO farmer (farmer_name, phone_no, village, district_id)
                VALUES (%s, %s, %s, %s)
                RETURNING farmer_id;
                """,
                (profile.farmer_name, profile.phone_no, profile.village, profile.district_id),
            )
            farmer_id = cur.fetchone()["farmer_id"]
            cur.execute(
                """
                INSERT INTO users (farmer_id, email, password_hash, role)
                VALUES (%s, %s, %s, 'Owner');
                """,
                (farmer_id, profile.email.lower(), password_hash),
            )

    return {"message": "Sign-up complete. You can now sign in with your email and password."}


@auth.post("/auth/login", summary="Sign in")
def login(credentials: LoginInput, response: Response):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, farmer_id, email, role, password_hash FROM users WHERE LOWER(email) = LOWER(%s);",
                (credentials.email.strip(),),
            )
            user = cur.fetchone()
    if user is None or not verify_password(user["password_hash"], credentials.password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")

    for old_token, (_, expiry) in list(SESSIONS.items()):
        if expiry < time.time():
            SESSIONS.pop(old_token, None)
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = (user["user_id"], time.time() + 8 * 60 * 60)
    response.set_cookie(
        "apple_supply_session",
        token,
        max_age=8 * 60 * 60,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite="strict",
        path="/",
    )
    return {
        "email": user["email"],
        "account_type": "owner" if user["farmer_id"] is None else "farmer",
        "farmer_id": user["farmer_id"],
    }


@auth.get("/auth/me", summary="Get the signed-in account")
def who_am_i(user: dict = Depends(get_current_user)):
    return {
        "email": user["email"],
        "account_type": "owner" if user["farmer_id"] is None else "farmer",
        "farmer_id": user["farmer_id"],
    }


@auth.post("/auth/logout", summary="Sign out")
def logout(request: Request, response: Response, user: dict = Depends(get_current_user)):
    token = request.cookies.get("apple_supply_session")
    SESSIONS.pop(token or "", None)
    response.delete_cookie("apple_supply_session", path="/", samesite="strict")
    return {"status": "signed out"}


def get_connection():
    if not DATABASE_URL:
        raise HTTPException(
            status_code=503,
            detail="Database is not configured. Set DATABASE_URL in backend/.env.",
        )
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


@app.exception_handler(psycopg.Error)
async def handle_database_error(request: Request, exc: psycopg.Error):
    """Translate database failures to useful, non-sensitive API responses."""
    state = exc.sqlstate
    if isinstance(exc, psycopg.OperationalError):
        status_code, detail = 503, "The database is unavailable."
    elif state == "23505":
        status_code, detail = 409, "A record with these unique values already exists."
    elif state == "23503":
        status_code, detail = 404, "A referenced record does not exist."
    elif state in {"23514", "23502", "22001", "22003", "22P02", "P0001"}:
        status_code, detail = 422, "The request violates a database rule."
    else:
        status_code, detail = 500, "The database could not complete the request."
    logger.error(
        "Database request failed with SQLSTATE %s",
        state,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(status_code=status_code, content={"detail": detail})


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/app/")


@app.get("/health/live", tags=["health"], summary="Liveness check")
def health_live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Database readiness check")
def health_ready():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
    return {"status": "ready", "database": "connected"}


def fetch_page(
    cur,
    *,
    fields: str,
    from_clause: str,
    filters: list[tuple[str, object | None]],
    order_by: str,
    limit: int,
    offset: int,
    extra_where: str = "",
):
    """Run a paginated query. SQL fragments are defined only in this module."""
    active = [(column, value) for column, value in filters if value is not None]
    clauses = [f"{column} = %s" for column, _ in active]
    if extra_where:
        clauses.append(extra_where)
    where_sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params = [value for _, value in active]
    cur.execute(f"SELECT COUNT(*) AS total FROM {from_clause}{where_sql};", params)
    total = cur.fetchone()["total"]
    cur.execute(
        f"SELECT {fields} FROM {from_clause}{where_sql} "
        f"ORDER BY {order_by} LIMIT %s OFFSET %s;",
        [*params, limit, offset],
    )
    return {"items": cur.fetchall(), "total": total, "limit": limit, "offset": offset}


PageLimit = Annotated[int, Query(ge=1, le=500)]
PageOffset = Annotated[int, Query(ge=0, le=1_000_000)]


class DistrictOut(BaseModel):
    district_id: int
    district_name: str


class DistrictPage(BaseModel):
    items: list[DistrictOut]
    total: int
    limit: int
    offset: int


@api.get("/districts", response_model=DistrictPage, tags=["districts"], summary="List districts")
def list_districts(
    district_id: int | None = Query(default=None, gt=0),
    district_name: str | None = Query(default=None, min_length=1, max_length=50),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur, fields="district_id, district_name", from_clause="districts",
                filters=[
                    ("district_id", district_id),
                    ("district_name", district_name),
                    ("district_id", user["district_id"]),
                ],
                order_by="district_name", limit=limit, offset=offset,
            )


@api.get("/farmers", tags=["farmers"], summary="List farmers")
def list_farmers(
    farmer_id: int | None = Query(default=None, gt=0),
    district_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields="f.farmer_id, f.farmer_name, f.phone_no, f.village, f.district_id, d.district_name",
                from_clause="farmer f JOIN districts d ON d.district_id = f.district_id",
                filters=[
                    ("f.farmer_id", farmer_id),
                    ("f.district_id", district_id),
                    ("f.farmer_id", farmer_scope(user)),
                ],
                order_by="f.farmer_name, f.farmer_id", limit=limit, offset=offset,
            )


@api.get("/users", tags=["users"], summary="List user accounts")
def list_users(
    user_id: int | None = Query(default=None, gt=0),
    farmer_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    require_owner(user)
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "u.user_id, u.farmer_id, u.email, u.created_at, f.farmer_name, "
                    "CASE WHEN u.farmer_id IS NULL THEN 'Owner' ELSE 'Farmer' END AS account_type"
                ),
                from_clause="users u LEFT JOIN farmer f ON f.farmer_id = u.farmer_id",
                filters=[("u.user_id", user_id), ("u.farmer_id", farmer_id)],
                order_by="u.email, u.user_id",
                limit=limit,
                offset=offset,
            )


@api.get("/orchards", tags=["orchards"], summary="List orchards")
def list_orchards(
    orchard_id: int | None = Query(default=None, gt=0),
    farmer_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields="o.orchard_id, o.orchard_name, o.area_kanals, o.farmer_id, f.farmer_name",
                from_clause="orchard o JOIN farmer f ON f.farmer_id = o.farmer_id",
                filters=[
                    ("o.orchard_id", orchard_id),
                    ("o.farmer_id", farmer_id),
                    ("o.farmer_id", farmer_scope(user)),
                ],
                order_by="o.orchard_name, o.orchard_id", limit=limit, offset=offset,
            )


@api.get("/apple-boxes", tags=["inventory"], summary="List packed box batches")
def list_apple_boxes(
    box_batch_id: int | None = Query(default=None, gt=0),
    orchard_id: int | None = Query(default=None, gt=0),
    grade: str | None = Query(default=None, pattern=r"^(Gift|Superfine|Roll|Pitthoo|Culled)$"),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "ab.box_batch_id, ab.orchard_id, o.orchard_name, ab.variety_name, "
                    "ab.grade, ab.layers, ab.box_count, ab.packed_date"
                ),
                from_clause="apple_boxes ab JOIN orchard o ON o.orchard_id = ab.orchard_id",
                filters=[
                    ("ab.box_batch_id", box_batch_id),
                    ("ab.orchard_id", orchard_id),
                    ("ab.grade", grade),
                    ("o.farmer_id", farmer_scope(user)),
                ],
                order_by="ab.packed_date DESC, ab.box_batch_id DESC",
                limit=limit, offset=offset,
            )


@api.get("/inventory", tags=["inventory"], summary="Show remaining boxes by batch")
def get_inventory(
    farmer_id: int | None = Query(default=None, gt=0),
    orchard_id: int | None = Query(default=None, gt=0),
    remaining_only: bool = True,
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "box_batch_id, farmer_id, farmer_name, orchard_id, orchard_name, "
                    "variety_name, grade, packed_date, total_boxes, boxes_dispatched, remaining_boxes"
                ),
                from_clause="v_box_inventory",
                filters=[
                    ("farmer_id", farmer_scope(user) if farmer_scope(user) is not None else farmer_id),
                    ("orchard_id", orchard_id),
                ],
                order_by="packed_date DESC, box_batch_id DESC",
                limit=limit, offset=offset,
                extra_where="remaining_boxes > 0" if remaining_only else "",
            )


@api.get("/dispatches", tags=["dispatches"], summary="List dispatches")
def list_dispatches(
    dispatch_id: int | None = Query(default=None, gt=0),
    box_batch_id: int | None = Query(default=None, gt=0),
    farmer_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "d.dispatch_id, d.box_batch_id, f.farmer_id, f.farmer_name, "
                    "d.buyer_or_mandi, d.truck_no, d.boxes_sent, d.rate_per_box, "
                    "d.transport_cost, d.mandi_commission, d.misc_deductions, d.dispatch_date"
                ),
                from_clause=(
                    "dispatches d JOIN apple_boxes ab ON ab.box_batch_id = d.box_batch_id "
                    "JOIN orchard o ON o.orchard_id = ab.orchard_id "
                    "JOIN farmer f ON f.farmer_id = o.farmer_id"
                ),
                filters=[
                    ("d.dispatch_id", dispatch_id),
                    ("d.box_batch_id", box_batch_id),
                    ("f.farmer_id", farmer_id),
                    ("f.farmer_id", farmer_scope(user)),
                ],
                order_by="d.dispatch_date DESC, d.dispatch_id DESC",
                limit=limit, offset=offset,
            )


@api.get("/payments", tags=["payments"], summary="List received payments")
def list_payments(
    payment_id: int | None = Query(default=None, gt=0),
    dispatch_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "p.payment_id, p.dispatch_id, f.farmer_name, d.buyer_or_mandi, "
                    "p.amount_paid, p.payment_date, p.payment_mode"
                ),
                from_clause=(
                    "payments_received p JOIN dispatches d ON d.dispatch_id = p.dispatch_id "
                    "JOIN apple_boxes ab ON ab.box_batch_id = d.box_batch_id "
                    "JOIN orchard o ON o.orchard_id = ab.orchard_id "
                    "JOIN farmer f ON f.farmer_id = o.farmer_id"
                ),
                filters=[
                    ("p.payment_id", payment_id),
                    ("p.dispatch_id", dispatch_id),
                    ("o.farmer_id", farmer_scope(user)),
                ],
                order_by="p.payment_date DESC, p.payment_id DESC",
                limit=limit, offset=offset,
            )


@api.get("/expenses", tags=["expenses"], summary="List orchard expenses")
def list_expenses(
    expense_id: int | None = Query(default=None, gt=0),
    orchard_id: int | None = Query(default=None, gt=0),
    farmer_id: int | None = Query(default=None, gt=0),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "e.expense_id, e.orchard_id, o.orchard_name, f.farmer_name, "
                    "e.category, e.amount, e.expense_date, e.notes"
                ),
                from_clause=(
                    "expenses e JOIN orchard o ON o.orchard_id = e.orchard_id "
                    "JOIN farmer f ON f.farmer_id = o.farmer_id"
                ),
                filters=[
                    ("e.expense_id", expense_id),
                    ("e.orchard_id", orchard_id),
                    ("f.farmer_id", farmer_id),
                    ("f.farmer_id", farmer_scope(user)),
                ],
                order_by="e.expense_date DESC, e.expense_id DESC",
                limit=limit, offset=offset,
            )


@api.get("/profit", tags=["reports"], summary="Annual profit by orchard")
def get_annual_profit(
    farmer_id: int | None = Query(default=None, gt=0),
    year: int | None = Query(default=None, ge=1900, le=2100),
    user: dict = Depends(get_current_user),
):
    if farmer_scope(user) is not None:
        farmer_id = farmer_scope(user)
    conditions = []
    params: list[object] = []
    if farmer_id is not None:
        conditions.append("farmer_id = %s")
        params.append(farmer_id)
    if year is not None:
        conditions.append("year = %s")
        params.append(year)
    where_sql = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT * FROM v_annual_profit{where_sql} ORDER BY year DESC, net_profit DESC;",
                params,
            )
            return cur.fetchall()


@api.get("/pending-dues", tags=["reports"], summary="List unpaid dispatch balances")
def get_pending_dues(
    farmer_id: int | None = Query(default=None, gt=0),
    user: dict = Depends(get_current_user),
):
    if farmer_scope(user) is not None:
        farmer_id = farmer_scope(user)
    with get_connection() as conn:
        with conn.cursor() as cur:
            if farmer_id is None:
                cur.execute(
                    "SELECT * FROM v_pending_dues ORDER BY dispatch_date DESC, dispatch_id DESC;"
                )
            else:
                cur.execute(
                    "SELECT * FROM v_pending_dues WHERE farmer_id = %s "
                    "ORDER BY dispatch_date DESC, dispatch_id DESC;",
                    (farmer_id,),
                )
            return cur.fetchall()


@api.get("/dispatch-balances", tags=["reports"], summary="Audit every dispatch payment balance")
def get_dispatch_balances(
    farmer_id: int | None = Query(default=None, gt=0),
    payment_status: str | None = Query(
        default=None, pattern=r"^(Pending|Paid|Overpaid)$"
    ),
    limit: PageLimit = 100,
    offset: PageOffset = 0,
    user: dict = Depends(get_current_user),
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            return fetch_page(
                cur,
                fields=(
                    "dispatch_id, farmer_id, farmer_name, orchard_id, orchard_name, "
                    "buyer_or_mandi, dispatch_date, net_receivable, total_paid, "
                    "balance, payment_status"
                ),
                from_clause="v_dispatch_balances",
                filters=[
                    ("farmer_id", farmer_scope(user) if farmer_scope(user) is not None else farmer_id),
                    ("payment_status", payment_status),
                ],
                order_by="dispatch_date DESC, dispatch_id DESC",
                limit=limit,
                offset=offset,
            )


Text50 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Text100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
EmailAddress = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=6, max_length=100,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]
TruckNumber = Annotated[str, StringConstraints(pattern=r"^JK[0-9]{2}[A-Z]{1,2}[0-9]{4}$")]
AreaKanals = Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=2)]
Money8 = Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]
Money10 = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
NonNegativeMoney10 = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]

ExpenseCategory = Literal[
    "Labor", "Fertilizer", "Insecticide", "Pesticide",
    "Packaging", "Pruning", "Irrigation", "Other",
]
PaymentMode = Literal["Cash", "UPI", "Bank Transfer", "Cheque"]
AppleGrade = Literal["Gift", "Superfine", "Roll", "Pitthoo", "Culled"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpenseCreate(InputModel):
    orchard_id: int = Field(gt=0)
    category: ExpenseCategory
    amount: Money10
    expense_date: date = Field(default_factory=date.today)
    notes: str | None = Field(default=None, max_length=200)


class PaymentCreate(InputModel):
    dispatch_id: int = Field(gt=0)
    amount_paid: Money10
    payment_date: date = Field(default_factory=date.today)
    payment_mode: PaymentMode


class DistrictCreate(InputModel):
    district_name: Text50


class FarmerCreate(InputModel):
    farmer_name: Text50
    phone_no: Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
    village: Text50
    district_id: int = Field(gt=0)


class UserCreate(InputModel):
    farmer_id: int = Field(gt=0)
    email: EmailAddress
    password: str = Field(min_length=8, max_length=128)


class OrchardCreate(InputModel):
    orchard_name: Text50
    area_kanals: AreaKanals
    farmer_id: int = Field(gt=0)


class AppleBoxCreate(InputModel):
    orchard_id: int = Field(gt=0)
    variety_name: Text50
    grade: AppleGrade
    layers: int = Field(ge=2, le=7)
    box_count: int = Field(gt=0)
    packed_date: date = Field(default_factory=date.today)


class DispatchCreate(InputModel):
    box_batch_id: int = Field(gt=0)
    buyer_or_mandi: Text100
    truck_no: TruckNumber
    boxes_sent: int = Field(gt=0)
    rate_per_box: Money8
    transport_cost: NonNegativeMoney10 = Decimal("0.00")
    mandi_commission: NonNegativeMoney10 = Decimal("0.00")
    misc_deductions: NonNegativeMoney10 = Decimal("0.00")
    dispatch_date: date = Field(default_factory=date.today)


@api.post(
    "/districts",
    status_code=201,
    response_model=DistrictOut,
    tags=["districts"],
    summary="Create a district",
)
def add_district(district: DistrictCreate, user: dict = Depends(get_current_user)):
    require_owner(user)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO districts (district_name) VALUES (%s) RETURNING *;",
                (district.district_name,),
            )
            return cur.fetchone()


@api.post("/farmers", status_code=201, tags=["farmers"], summary="Create a farmer")
def add_farmer(farmer: FarmerCreate, user: dict = Depends(get_current_user)):
    require_owner(user)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO farmer (farmer_name, phone_no, village, district_id)
                VALUES (%s, %s, %s, %s)
                RETURNING *;
                """,
                (farmer.farmer_name, farmer.phone_no, farmer.village, farmer.district_id),
            )
            return cur.fetchone()


@api.post("/users", status_code=201, tags=["users"], summary="Create a user account")
def add_user(user: UserCreate, current_user: dict = Depends(get_current_user)):
    require_owner(current_user)
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", user.password.encode("utf-8"), salt.encode(), 600_000)
    password_hash = "pbkdf2_sha256" + "$" + salt + "$" + digest.hex()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (farmer_id, email, password_hash, role)
                VALUES (%s, %s, %s, 'Owner')
                ON CONFLICT (farmer_id) DO UPDATE
                    SET email = EXCLUDED.email,
                        password_hash = EXCLUDED.password_hash,
                        role = 'Owner'
                RETURNING user_id, farmer_id, email, role, created_at;
                """,
                (user.farmer_id, user.email.lower(), password_hash),
            )
            return cur.fetchone()


@api.post("/orchards", status_code=201, tags=["orchards"], summary="Create an orchard")
def add_orchard(orchard: OrchardCreate, user: dict = Depends(get_current_user)):
    farmer_id = farmer_scope(user) or orchard.farmer_id
    with get_connection() as conn:
        with conn.cursor() as cur:
            if farmer_scope(user) is not None and orchard.farmer_id != farmer_id:
                raise HTTPException(status_code=403, detail="You can only add orchards to your own farmer account.")
            cur.execute(
                """
                INSERT INTO orchard (orchard_name, area_kanals, farmer_id)
                VALUES (%s, %s, %s)
                RETURNING *;
                """,
                (orchard.orchard_name, orchard.area_kanals, farmer_id),
            )
            return cur.fetchone()


@api.post("/apple-boxes", status_code=201, tags=["inventory"], summary="Create a packed box batch")
def add_apple_boxes(batch: AppleBoxCreate, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            ensure_farmer_owns(cur, user, "orchard", "orchard_id", batch.orchard_id)
            cur.execute(
                """
                INSERT INTO apple_boxes
                    (orchard_id, variety_name, grade, layers, box_count, packed_date)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    batch.orchard_id, batch.variety_name, batch.grade, batch.layers,
                    batch.box_count, batch.packed_date,
                ),
            )
            return cur.fetchone()


@api.post("/dispatches", status_code=201, tags=["dispatches"], summary="Record a mandi dispatch")
def add_dispatch(dispatch: DispatchCreate, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            scope = farmer_scope(user)
            if scope is None:
                cur.execute(
                    "SELECT box_count FROM apple_boxes WHERE box_batch_id = %s FOR UPDATE;",
                    (dispatch.box_batch_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT ab.box_count
                    FROM apple_boxes ab
                    JOIN orchard o ON o.orchard_id = ab.orchard_id
                    WHERE ab.box_batch_id = %s AND o.farmer_id = %s
                    FOR UPDATE OF ab;
                    """,
                    (dispatch.box_batch_id, scope),
                )
            batch = cur.fetchone()
            if batch is None:
                detail = "Box batch not found." if scope is None else "Box batch not found for this farmer."
                raise HTTPException(status_code=404, detail=detail)

            cur.execute(
                "SELECT COALESCE(SUM(boxes_sent), 0) AS boxes_dispatched FROM dispatches WHERE box_batch_id = %s;",
                (dispatch.box_batch_id,),
            )
            boxes_dispatched = cur.fetchone()["boxes_dispatched"]
            boxes_left = batch["box_count"] - boxes_dispatched
            if dispatch.boxes_sent > boxes_left:
                raise HTTPException(
                    status_code=409,
                    detail=f"Only {boxes_left} boxes remain in this batch.",
                )
            cur.execute(
                """
                INSERT INTO dispatches (
                    box_batch_id, buyer_or_mandi, truck_no, boxes_sent, rate_per_box,
                    transport_cost, mandi_commission, misc_deductions, dispatch_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    dispatch.box_batch_id, dispatch.buyer_or_mandi, dispatch.truck_no,
                    dispatch.boxes_sent, dispatch.rate_per_box, dispatch.transport_cost,
                    dispatch.mandi_commission, dispatch.misc_deductions, dispatch.dispatch_date,
                ),
            )
            return cur.fetchone()


@api.post("/payments", status_code=201, tags=["payments"], summary="Record a received payment")
def add_payment(payment: PaymentCreate, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            if farmer_scope(user) is not None:
                cur.execute(
                    """
                    SELECT 1
                    FROM dispatches d
                    JOIN apple_boxes ab ON ab.box_batch_id = d.box_batch_id
                    JOIN orchard o ON o.orchard_id = ab.orchard_id
                    WHERE d.dispatch_id = %s AND o.farmer_id = %s;
                    """,
                    (payment.dispatch_id, farmer_scope(user)),
                )
                if cur.fetchone() is None:
                    raise HTTPException(status_code=404, detail="Dispatch not found for this farmer.")
            cur.execute(
                """
                INSERT INTO payments_received (dispatch_id, amount_paid, payment_date, payment_mode)
                VALUES (%s, %s, %s, %s)
                RETURNING *;
                """,
                (payment.dispatch_id, payment.amount_paid, payment.payment_date, payment.payment_mode),
            )
            return cur.fetchone()


@api.post("/expenses", status_code=201, tags=["expenses"], summary="Record an orchard expense")
def add_expense(expense: ExpenseCreate, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            ensure_farmer_owns(cur, user, "orchard", "orchard_id", expense.orchard_id)
            cur.execute(
                """
                INSERT INTO expenses (orchard_id, category, amount, expense_date, notes)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    expense.orchard_id, expense.category, expense.amount,
                    expense.expense_date, expense.notes,
                ),
            )
            return cur.fetchone()


app.include_router(auth)
app.include_router(api)
app.mount(
    "/app",
    StaticFiles(directory=Path(__file__).resolve().parent.parent / "frontend", html=True),
    name="frontend",
)
