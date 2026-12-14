-- Report queries filter by status and date; keep them indexed as volume grows.
CREATE INDEX IF NOT EXISTS invoices_report_date_idx
    ON invoices (status, invoice_date);
CREATE INDEX IF NOT EXISTS invoices_report_created_idx
    ON invoices (status, created_at);
CREATE INDEX IF NOT EXISTS payments_report_date_idx
    ON payments (transaction_date);
