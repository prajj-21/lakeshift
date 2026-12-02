# Running Lakeshift on Databricks Free Edition

This guide takes you from the ZIP to a working demo on Databricks, a set of screenshots, and a finished
GitHub repository.

## 1. Put the code on GitHub

```bash
unzip lakeshift.zip && cd lakeshift
git init -b main
git add .
git commit -m "Lakeshift: Cloud-to-Lakehouse Migration Accelerator"
# Create an empty repository on github.com (no README/licence), then:
git remote add origin https://github.com/<you>/lakeshift.git
git push -u origin main
```

The **CI** workflow runs on that first push: lint, 57 tests, live PostgreSQL and Spark. A green tick on the
repository page is the first thing to screenshot.

## 2. Bring the repository into Databricks

1. Sign in to Databricks Free Edition.
2. Go to **Workspace → (your user folder) → Create → Git folder**.
3. Paste the GitHub URL, choose provider **GitHub**, then **Create Git folder**. A public repository needs no
   credentials. For a private one, first add a GitHub personal access token under
   **Settings → Linked accounts**.

## 3. Run the end-to-end notebook

1. Open `notebooks/01_lakeshift_demo`.
2. Attach **Serverless** compute.
3. Click **Run all**. The first cell installs four small packages and restarts Python. The run then takes
   about a minute.

Widgets at the top control the target catalog (default `workspace`), the schema prefix (`lakeshift_`) and
the demo defect scenarios.

What gets created in Unity Catalog:

| Object | Contents |
|---|---|
| `workspace.lakeshift_bigquery_retail.*` | customers, products, orders, order_items |
| `workspace.lakeshift_snowflake_core.*` | fx_rates, gl_accounts, gl_transactions (BUDGETS is deliberately deferred) |
| `workspace.lakeshift_postgres_public.*` | accounts, contacts, opportunities, activities |
| `workspace.lakeshift_control.*` | 14 result tables (assessment, conversion, plan, validation, risks …) |
| Volume `workspace.lakeshift_control.reports` | `lakeshift_executive_report.pdf` and 14 CSVs |

Then open `notebooks/02_results_queries` and run it. Each cell can be turned into a chart with
**+ → Visualization**, or added to an **AI/BI dashboard**.

### Expected results (deterministic)

- Readiness **59/100**, "Ready with remediation".
- **11** tables loaded: **7 PASS**, **1 NEEDS REVIEW** (GL_TRANSACTIONS: DECIMAL landed as DOUBLE) and
  **3 FAIL**. The fails are order_items (36 rows missing), contacts (15 emails case-folded) and activities
  (100 INTERVAL values NULL). These are the documented demo scenarios.
- Set `demo_defects` to `false` and re-run: all **12** tables PASS.

## 4. Optional: deploy the Streamlit UI as a Databricks App

If your workspace offers **Apps**:

1. Go to **Compute → Apps → Create app → Custom**.
2. Name it `lakeshift`, then create it.
3. **Deploy** from the Git folder path; `app.yaml` and `requirements.txt` are picked up automatically.

The app runs the local simulation engine and needs no extra permissions. If Apps aren't available, run the
UI on your laptop with `streamlit run app/streamlit_app.py`; the screenshots look identical.

## 5. Screenshot checklist

Save the screenshots into `docs/screenshots/` with these names. The README already references the `app_*`
ones, which are included as captured from the app.

| File | What to capture |
|---|---|
| `databricks_01_run_all.png` | Notebook header + the "Readiness score / Objects / Completion" output cell |
| `databricks_02_assessment.png` | `display(a.by_platform)` and the complexity table |
| `databricks_03_conversion.png` | The side-by-side `ddl_crm` conversion with findings |
| `databricks_04_catalog.png` | Catalog Explorer showing `lakeshift_bigquery_retail.orders` (Delta, with sample data) |
| `databricks_05_history.png` | `DESCRIBE HISTORY` output (proof of a Delta write) |
| `databricks_06_validation.png` | Validation summary with PASS / NEEDS REVIEW / FAIL |
| `databricks_07_diff.png` | Record differences for `crm.public.contacts` |
| `databricks_08_volume.png` | The reports volume listing the PDF and CSVs |
| `databricks_09_sql.png` | A visualization from `02_results_queries` |
| `github_ci.png` | The green CI run on GitHub |

Commit them:

```bash
git add docs/screenshots && git commit -m "Add Databricks demo screenshots" && git push
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `%pip` cannot find `../requirements-databricks.txt` | Open the notebook from inside the Git folder, not a copied notebook |
| `PERMISSION_DENIED` creating a schema | Set the `catalog` widget to a catalog you can write to (Free Edition: `workspace`) |
| Volume write fails | Run the `CREATE VOLUME` cell first; Free Edition supports managed volumes in `workspace` |
| A table shows FAIL with demo defects on | Expected for the three scenarios above. Set `demo_defects=false` for a clean run |
