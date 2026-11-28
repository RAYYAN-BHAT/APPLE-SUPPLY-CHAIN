INSERT INTO districts (district_name)
VALUES ('Pulwama'), ('Shopian'), ('Baramulla'), ('Anantnag'), ('Kulgam');

INSERT INTO farmer (farmer_name, phone_no, village, district_id)
VALUES 
    ('Tariq Ahmad Dar', '9419012345', 'Rathsuna', 1),
    ('Bilal Ahmad Mir', '9906543210', 'Saimoh', 1),
    ('Ghulam Nabi Lone', '7006112233', 'Pinglish', 1),
    ('Javid Iqbal Bhat', '9797889900', 'Shikargah', 1),
    ('Farooq Ahmad Wani', '8899776655', 'Pastuna', 1);

INSERT INTO orchard (orchard_name, area_kanals, farmer_id)
VALUES 
    ('Rathsuna Bagh', 12.50, 1),
    ('Saimoh bagh', 8.00, 2),
    ('Pinglish bagh', 15.75, 3),
    ('Shikargah bagh', 10.25, 4),
    ('Pastuna bagh', 6.50, 5),
    ('Rathsuna bagh', 5.00, 1);

INSERT INTO apple_boxes (orchard_id, variety_name, grade, layers, box_count, packed_date)
VALUES 
    (1, 'Delicious', 'Superfine', 4, 120, '2026-10-10'),
    (1, 'American', 'Gift', 3, 45, '2026-10-12'),
    (2, 'Delicious', 'Roll', 5, 90, '2026-10-14'),
    (3, 'Kullu', 'Superfine', 4, 150, '2026-10-15'),
    (4, 'Maharaji', 'Pitthoo', 6, 80, '2026-10-16'),
    (5, 'Delicious', 'Culled', 7, 40, '2026-10-18');

INSERT INTO dispatches (box_batch_id, buyer_or_mandi, truck_no, boxes_sent, rate_per_box, transport_cost, mandi_commission, misc_deductions, dispatch_date)
VALUES 
    (1, 'Azadpur Mandi, Delhi', 'JK13AB4521', 100, 1150.00, 12000.00, 6900.00, 1500.00, '2026-10-11'),
    (2, 'Parimpora Mandi, Srinagar', 'JK01C8890', 45, 1450.00, 2250.00, 3260.00, 500.00, '2026-10-13'),
    (3, 'Sopore Fruit Mandi', 'JK03D1122', 90, 820.00, 4500.00, 3690.00, 900.00, '2026-10-15'),
    (4, 'Azadpur Mandi, Delhi', 'JK22A7744', 120, 1100.00, 14400.00, 7920.00, 1800.00, '2026-10-16');

INSERT INTO payments_received (dispatch_id, amount_paid, payment_date, payment_mode)
VALUES
    (1, 60000.00, '2026-10-18', 'Bank Transfer'),
    (1, 34600.00, '2026-10-25', 'Bank Transfer'),
    (2, 59240.00, '2026-10-15', 'UPI'),
    (3, 40000.00, '2026-10-20', 'Cash');

INSERT INTO expenses (orchard_id, category, amount, expense_date, notes)
VALUES
    (1, 'Pruning', 8500.00, '2026-02-15', 'Winter pruning labor'),
    (1, 'Fertilizer', 12000.00, '2026-03-20', 'DAP and potash'),
    (1, 'Pesticide', 14500.00, '2026-05-10', 'Fungicide spray round 1'),
    (1, 'Insecticide', 6200.00, '2026-06-18', 'Mite control'),
    (1, 'Labor', 18000.00, '2026-10-08', 'Harvesting and grading crew'),
    (1, 'Packaging', 16500.00, '2026-10-09', 'Cardboard boxes and trays'),
    (2, 'Fertilizer', 7500.00, '2026-03-22', 'Spring fertilizer'),
    (2, 'Labor', 11000.00, '2026-10-12', 'Picking and packing');
