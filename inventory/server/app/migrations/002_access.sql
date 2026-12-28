-- Когда человека заблокировали или удалили: ссылки, выданные раньше, его обратно не пустят.
ALTER TABLE memberships ADD COLUMN changed_at TIMESTAMPTZ;
CREATE INDEX operations_store ON operations (store_id, id DESC);
ALTER TABLE operation_checks ADD COLUMN server_currency TEXT CHECK (server_currency IN ('KZT', 'RUB'));   -- валюта, которую сервер увидел на снимке
