# Apple Supply Chain Management System

A small PostgreSQL and FastAPI app for farmer profiles, orchards, apple box batches, dispatches, payments, expenses, inventory, and annual reports. It includes a plain browser interface with owner and farmer sign-in.

## Requirements

- Windows, PowerShell, and Python 3.10 or newer
- PostgreSQL 13 or newer

## First-time setup

Run these steps from the project folder, D:\SQL\Apple-supply-chain.

### 1. Create a PostgreSQL database

Open PowerShell and start PostgreSQL:

    psql -U postgres

At the postgres prompt, create the database, then exit:

    CREATE DATABASE apple_supply_chain;
    \q

Do this once. If the database already exists, reuse it instead of creating it again.

### 2. Configure the database connection

If backend/.env does not exist, copy the example file:

    Copy-Item backend/.env.example backend/.env

Open backend/.env and set DATABASE_URL to match your PostgreSQL username, password, host, port, and database name. For example:

    DATABASE_URL=postgresql://postgres:your_password@localhost:5432/apple_supply_chain

Keep backend/.env private. It is ignored by Git. Commit backend/.env.example, not backend/.env.

### 3. Create the tables and report views

Run:

    psql -U postgres -d apple_supply_chain -f database/schema.sql
    psql -U postgres -d apple_supply_chain -f database/views.sql

### 4. Choose whether to load sample data

To include example districts, farmers, orchards, batches, dispatches, payments, and expenses, run:

    psql -U postgres -d apple_supply_chain -f database/seed.sql

To start with an empty database, skip that command. The owner can add districts, and farmers can sign up afterward.

Run seed.sql only once on a fresh database. It inserts the same sample rows each time and will cause duplicate errors if repeated. If it was already loaded, keep using that database and do not load it again.

### 5. Install Python dependencies

From the project folder:

    python -m venv .venv
    .venv\Scripts\Activate.ps1
    python -m pip install -r backend/requirements.txt

### 6. Create the database owner account

Run this once after the database tables are created:

    python backend/create_owner.py

Enter the owner's email and password when prompted. This account can view and manage all records.

### 7. Start the app

    uvicorn backend.main:app --reload

Keep the terminal open. Open the app at http://127.0.0.1:8000/. The API docs are at http://127.0.0.1:8000/docs.

## How sign-up and access work

1. The owner signs in with the account created in step 6.
2. The owner adds district names.
3. A new farmer opens the same app, fills in Farmer sign-up, and chooses a district. The app creates the farmer profile and login together; the farmer does not enter database IDs.
4. The farmer signs in with the email and password they chose.
5. Farmers can view and add their own orchards and related batches, dispatches, payments, and expenses. The API restricts their records to their farmer account. The owner can view all farmers' records.

If a farmer already exists in seeded data, they should not sign up again with the same phone number. The owner can create a sign-in account linked to that existing farmer from the Farmer sign-in accounts section. Saving for that farmer again resets the account email and password.

Database IDs are generated automatically and may have gaps. The app uses them internally for relationships and shows names in dropdowns.

## API overview

Collection GET routes list records and accept optional filters, including IDs. POST routes create records. Reports include:

- GET /inventory
- GET /profit
- GET /pending-dues
- GET /dispatch-balances
- POST /auth/signup
- POST /auth/login
- POST /auth/logout

The OpenAPI document is available at http://127.0.0.1:8000/openapi.json. The schema documents the inputs and responses.

## Project files

- database/schema.sql: tables, row-level constraints, and indexes
- database/views.sql: inventory, payment balances, pending dues, and annual profit
- database/seed.sql: optional example data for a fresh database
- backend/main.py: API, sign-in, validation, and owner/farmer data access
- backend/create_owner.py: one-time owner account setup
- frontend/: sign-in, sign-up, data-entry forms, lists, and reports

Browser sessions last up to eight hours and are held in memory. Run one Uvicorn process for local use. For HTTPS hosting, set SESSION_COOKIE_SECURE=true in backend/.env.
