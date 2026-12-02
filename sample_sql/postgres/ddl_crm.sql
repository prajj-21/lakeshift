-- object_type: DDL
CREATE TYPE opp_stage AS ENUM ('prospect', 'qualified', 'proposal', 'won', 'lost');

CREATE TABLE public.accounts (
  account_id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  industry TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  settings JSONB
);

CREATE TABLE public.contacts (
  contact_id SERIAL PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES public.accounts (account_id),
  email CITEXT NOT NULL UNIQUE,
  phone TEXT,
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);
