CREATE TABLE IF NOT EXISTS districts (
    district_id INT GENERATED ALWAYS AS IDENTITY,
    district_name VARCHAR(50) NOT NULL UNIQUE,
    CONSTRAINT pk_districts PRIMARY KEY (district_id)
);

CREATE TABLE IF NOT EXISTS farmer (
    farmer_id INT GENERATED ALWAYS AS IDENTITY,
    farmer_name VARCHAR(50) NOT NULL,
    phone_no VARCHAR(10) NOT NULL UNIQUE,
    village VARCHAR(50) NOT NULL,
    district_id INT NOT NULL,
    CONSTRAINT pk_farmer PRIMARY KEY (farmer_id),
    CONSTRAINT chk_valid_phn CHECK (phone_no ~ '^[0-9]{10}$'),
    CONSTRAINT fk_farmer_district FOREIGN KEY (district_id) REFERENCES districts(district_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS users (
    user_id INT GENERATED ALWAYS AS IDENTITY,
    farmer_id INT UNIQUE,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'Owner',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_users PRIMARY KEY (user_id),
    CONSTRAINT fk_user_farmer FOREIGN KEY (farmer_id) REFERENCES farmer(farmer_id) ON DELETE CASCADE,
    CONSTRAINT chk_valid_role CHECK (role IN ('Owner', 'Manager', 'Admin'))
);

CREATE TABLE IF NOT EXISTS orchard (
    orchard_id INT GENERATED ALWAYS AS IDENTITY,
    orchard_name VARCHAR(50) NOT NULL,
    area_kanals NUMERIC(6, 2) NOT NULL,
    farmer_id INT NOT NULL,
    CONSTRAINT pk_orchard PRIMARY KEY (orchard_id),
    CONSTRAINT chk_area CHECK (area_kanals > 0),
    CONSTRAINT fk_farmer FOREIGN KEY (farmer_id) REFERENCES farmer(farmer_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS apple_boxes (
    box_batch_id INT GENERATED ALWAYS AS IDENTITY,
    orchard_id INT NOT NULL,
    variety_name VARCHAR(50) NOT NULL,
    grade VARCHAR(20) NOT NULL,
    layers INT NOT NULL,
    box_count INT NOT NULL,
    packed_date DATE NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT pk_apple_boxes PRIMARY KEY (box_batch_id),
    CONSTRAINT fk_box_orchard FOREIGN KEY (orchard_id) REFERENCES orchard(orchard_id) ON DELETE RESTRICT,
    CONSTRAINT chk_valid_grade CHECK (grade IN ('Gift', 'Superfine', 'Roll', 'Pitthoo', 'Culled')),
    CONSTRAINT chk_valid_layers CHECK (layers BETWEEN 2 AND 7),
    CONSTRAINT chk_positive_boxes CHECK (box_count > 0)
);

CREATE TABLE IF NOT EXISTS dispatches (
    dispatch_id INT GENERATED ALWAYS AS IDENTITY,
    box_batch_id INT NOT NULL,
    buyer_or_mandi VARCHAR(100) NOT NULL,
    truck_no VARCHAR(15) NOT NULL,
    boxes_sent INT NOT NULL,
    rate_per_box NUMERIC(8, 2) NOT NULL,
    transport_cost NUMERIC(10, 2) NOT NULL DEFAULT 0,
    mandi_commission NUMERIC(10, 2) NOT NULL DEFAULT 0,
    misc_deductions NUMERIC(10, 2) NOT NULL DEFAULT 0,
    dispatch_date DATE NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT pk_dispatches PRIMARY KEY (dispatch_id),
    CONSTRAINT fk_dispatch_batch FOREIGN KEY (box_batch_id) REFERENCES apple_boxes(box_batch_id) ON DELETE RESTRICT,
    CONSTRAINT chk_truck_plate CHECK (truck_no ~ '^JK[0-9]{2}[A-Z]{1,2}[0-9]{4}$'),
    CONSTRAINT chk_positive_dispatch CHECK (boxes_sent > 0 AND rate_per_box > 0),
    CONSTRAINT chk_non_negative_costs CHECK (transport_cost >= 0 AND mandi_commission >= 0 AND misc_deductions >= 0),
    CONSTRAINT chk_non_negative_net_receivable CHECK (
        (boxes_sent * rate_per_box) - transport_cost - mandi_commission - misc_deductions >= 0
    )
);

CREATE TABLE IF NOT EXISTS payments_received (
    payment_id INT GENERATED ALWAYS AS IDENTITY,
    dispatch_id INT NOT NULL,
    amount_paid NUMERIC(10, 2) NOT NULL,
    payment_date DATE NOT NULL DEFAULT CURRENT_DATE,
    payment_mode VARCHAR(20) NOT NULL,
    CONSTRAINT pk_payments PRIMARY KEY (payment_id),
    CONSTRAINT fk_payment_dispatch FOREIGN KEY (dispatch_id) REFERENCES dispatches(dispatch_id) ON DELETE RESTRICT,
    CONSTRAINT chk_positive_payment CHECK (amount_paid > 0),
    CONSTRAINT chk_payment_mode CHECK (payment_mode IN ('Cash', 'UPI', 'Bank Transfer', 'Cheque'))
);

CREATE TABLE IF NOT EXISTS expenses (
    expense_id INT GENERATED ALWAYS AS IDENTITY,
    orchard_id INT NOT NULL,
    category VARCHAR(30) NOT NULL,
    amount NUMERIC(10, 2) NOT NULL,
    expense_date DATE NOT NULL DEFAULT CURRENT_DATE,
    notes VARCHAR(200),
    CONSTRAINT pk_expenses PRIMARY KEY (expense_id),
    CONSTRAINT fk_expense_orchard FOREIGN KEY (orchard_id) REFERENCES orchard(orchard_id) ON DELETE RESTRICT,
    CONSTRAINT chk_expense_category CHECK (
        category IN ('Labor', 'Fertilizer', 'Insecticide', 'Pesticide', 'Packaging', 'Pruning', 'Irrigation', 'Other')
    ),
    CONSTRAINT chk_positive_expense CHECK (amount > 0)
);

CREATE INDEX IF NOT EXISTS idx_farmer_district_id ON farmer(district_id);
CREATE INDEX IF NOT EXISTS idx_orchard_farmer_id ON orchard(farmer_id);
CREATE INDEX IF NOT EXISTS idx_apple_boxes_orchard_id ON apple_boxes(orchard_id);
CREATE INDEX IF NOT EXISTS idx_dispatches_batch_date ON dispatches(box_batch_id, dispatch_date);
CREATE INDEX IF NOT EXISTS idx_payments_dispatch_id ON payments_received(dispatch_id);
CREATE INDEX IF NOT EXISTS idx_expenses_orchard_date ON expenses(orchard_id, expense_date);
