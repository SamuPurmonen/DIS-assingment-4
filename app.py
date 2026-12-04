import os
from datetime import datetime
from typing import Any

import pandas as pd
import psycopg
from psycopg import sql
from pymongo import MongoClient
import streamlit as st

# ------------------------------------------------------------
# Configuration
# Set PG_DSN and MONGO_URI as environment variables.
# ------------------------------------------------------------
st.set_page_config(
    page_title="Sales Transaction Browser",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

PG_DSN = os.getenv(
    "PG_DSN",
    "host=localhost port=5432 dbname=assingment_4 user=postgres password=CHANGE_ME"
)
MONGO_URI = os.getenv("MONGO_URI", "mongodb+srv://USERNAME:PASSWORD@YOUR_CLUSTER/")
PG_SCHEMA = os.getenv("PG_SCHEMA", "public")
PG_TABLE = os.getenv("PG_TABLE", "transactions")
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "assingment_4")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "transactions")

PAGE_SIZE_OPTIONS = [10, 25, 50, 100]

# Fields shown in the compact browsing table, in preferred order.
PREVIEW_FIELDS = [
    "Transaction_ID", "Order_ID", "Customer_Name", "Order_Date",
    "Product_Name", "Quantity", "Sales_Amount", "Profit", "Order_Status"
]

DETAIL_GROUPS = {
    "Transaction": [
        "Transaction_ID", "Order_ID", "Order_Date", "Order_Time", "Order_Year",
        "Order_Status", "Sales_Channel"
    ],
    "Customer": [
        "Customer_ID", "Customer_Name", "Customer_Age", "Customer_Gender",
        "Customer_Segment", "Customer_Rating"
    ],
    "Product and sales": [
        "Product_ID", "Product_Name", "Product_Category", "Product_Subcategory",
        "Quantity", "Unit_Price", "Discount_Percentage", "Sales_Amount",
        "Cost_Amount", "Profit", "Payment_Method", "Promotion_Code"
    ],
    "Delivery and location": [
        "Shipping_Method", "Delivery_Days", "Return_Flag", "Return_Reason",
        "Store_ID", "Store_Name", "Country", "Region", "City"
    ],
    "Other": [
        "Sales_Representative", "Inventory_Level", "_version", "_last_updated"
    ],
}


def clean_value(value: Any) -> Any:
    """Convert database-specific values into values Streamlit can display."""
    if value is None:
        return None
    if isinstance(value, (datetime,)):
        return value.isoformat(sep=" ")
    if hasattr(value, "isoformat") and not isinstance(value, str):
        try:
            return value.isoformat()
        except Exception:
            pass
    if isinstance(value, dict):
        return str(value)
    if isinstance(value, list):
        return str(value)
    return value


@st.cache_resource
def get_mongo_client(uri: str):
    return MongoClient(uri, serverSelectionTimeoutMS=7000)


def get_pg_connection():
    return psycopg.connect(PG_DSN, connect_timeout=7)


def get_mongo_collection():
    client = get_mongo_client(MONGO_URI)
    return client[MONGO_DATABASE][MONGO_COLLECTION]


def check_connections():
    statuses = {"PostgreSQL": False, "MongoDB": False}
    errors = {}

    try:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        statuses["PostgreSQL"] = True
    except Exception as exc:
        errors["PostgreSQL"] = str(exc)

    try:
        get_mongo_client(MONGO_URI).admin.command("ping")
        statuses["MongoDB"] = True
    except Exception as exc:
        errors["MongoDB"] = str(exc)

    return statuses, errors


def pg_columns():
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
                """,
                (PG_SCHEMA, PG_TABLE),
            )
            return [row[0] for row in cur.fetchall()]


def pg_count(search_id=None):
    table = sql.SQL("{}.{}").format(
        sql.Identifier(PG_SCHEMA), sql.Identifier(PG_TABLE)
    )
    query = sql.SQL("SELECT COUNT(*) FROM {}").format(table)
    params = ()
    if search_id:
        query += sql.SQL(' WHERE "Transaction_ID" = %s')
        params = (search_id,)
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchone()[0]


def pg_fetch_page(offset, limit, search_id=None):
    table = sql.SQL("{}.{}").format(
        sql.Identifier(PG_SCHEMA), sql.Identifier(PG_TABLE)
    )
    query = sql.SQL("SELECT * FROM {}").format(table)
    params = []
    if search_id:
        query += sql.SQL(' WHERE "Transaction_ID" = %s')
        params.append(search_id)
    query += sql.SQL(' ORDER BY "Transaction_ID" LIMIT %s OFFSET %s')
    params.extend([limit, offset])

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            names = [desc.name for desc in cur.description]
            return [
                {name: clean_value(value) for name, value in zip(names, row)}
                for row in cur.fetchall()
            ]


def pg_find_one(transaction_id):
    rows = pg_fetch_page(0, 1, transaction_id)
    return rows[0] if rows else None


def mongo_count(search_id=None):
    query = {"Transaction_ID": search_id} if search_id else {}
    return get_mongo_collection().count_documents(query)


def mongo_fetch_page(offset, limit, search_id=None):
    query = {"Transaction_ID": search_id} if search_id else {}
    cursor = (
        get_mongo_collection()
        .find(query, {"_id": 0})
        .sort("Transaction_ID", 1)
        .skip(offset)
        .limit(limit)
    )
    return [
        {key: clean_value(value) for key, value in row.items()}
        for row in cursor
    ]


def mongo_find_one(transaction_id):
    row = get_mongo_collection().find_one(
        {"Transaction_ID": transaction_id}, {"_id": 0}
    )
    if not row:
        return None
    return {key: clean_value(value) for key, value in row.items()}


def combined_search(transaction_id):
    """Fetch exact ID from each store and label whether it is shared."""
    pg_record = pg_find_one(transaction_id)
    mongo_record = mongo_find_one(transaction_id)
    results = []
    if pg_record and mongo_record:
        results.append({"record": pg_record, "location": "BOTH"})
    elif pg_record:
        results.append({"record": pg_record, "location": "PostgreSQL only"})
    elif mongo_record:
        results.append({"record": mongo_record, "location": "MongoDB only"})
    return results


def combined_page(offset, limit):
    """
    Build a de-duplicated combined browser.
    For this assignment's dataset size (~36k records), loading IDs and records
    is reasonable. Pagination is applied after de-duplication.
    """
    pg_rows = pg_fetch_page(0, 100000)
    mongo_rows = mongo_fetch_page(0, 100000)

    merged = {}
    for record in pg_rows:
        tid = record.get("Transaction_ID")
        if tid:
            merged[tid] = {"record": record, "location": "PostgreSQL only"}

    for record in mongo_rows:
        tid = record.get("Transaction_ID")
        if not tid:
            continue
        if tid in merged:
            merged[tid]["location"] = "BOTH"
        else:
            merged[tid] = {"record": record, "location": "MongoDB only"}

    all_rows = [merged[key] for key in sorted(merged)]
    return all_rows[offset:offset + limit], len(all_rows)


def render_record(record, location):
    st.markdown(f"### Transaction `{record.get('Transaction_ID', 'Unknown')}`")
    st.caption(f"Database location: {location}")

    for group_name, fields in DETAIL_GROUPS.items():
        available = [(field, record.get(field)) for field in fields if field in record]
        if not available:
            continue
        with st.expander(group_name, expanded=(group_name == "Transaction")):
            left, right = st.columns(2)
            for index, (field, value) in enumerate(available):
                target = left if index % 2 == 0 else right
                target.markdown(f"**{field.replace('_', ' ')}**")
                target.write("—" if value in (None, "") else value)

    # Show any extra fields not included in the groups.
    known = {field for fields in DETAIL_GROUPS.values() for field in fields}
    extra = {key: value for key, value in record.items() if key not in known}
    if extra:
        with st.expander("Other fields"):
            st.json(extra)


def render_table(records, location_label):
    if not records:
        st.info("No transactions found.")
        return

    frame = pd.DataFrame(records)
    columns = [field for field in PREVIEW_FIELDS if field in frame.columns]
    if not columns:
        columns = list(frame.columns[:9])
    st.dataframe(
        frame[columns],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Sales_Amount": st.column_config.NumberColumn("Sales amount", format="%.2f"),
            "Profit": st.column_config.NumberColumn("Profit", format="%.2f"),
        },
    )
    st.caption(f"{len(records)} record(s) shown · {location_label}")


def browse_single_database(database_name):
    st.subheader(f"Browse {database_name}")
    st.write("Browse records page by page, or enter a Transaction ID to find one record.")

    search_id = st.text_input(
        "Transaction ID",
        key=f"{database_name}_search",
        placeholder="e.g. T02016694",
    ).strip() or None

    page_size = st.selectbox(
        "Records per page", PAGE_SIZE_OPTIONS, index=1,
        key=f"{database_name}_page_size"
    )

    if database_name == "PostgreSQL":
        total = pg_count(search_id)
    else:
        total = mongo_count(search_id)

    if search_id:
        page_number = 1
        rows = (
            pg_fetch_page(0, page_size, search_id)
            if database_name == "PostgreSQL"
            else mongo_fetch_page(0, page_size, search_id)
        )
        st.metric("Matching records", total)
    else:
        pages = max(1, (total + page_size - 1) // page_size)
        page_number = st.number_input(
            "Page", min_value=1, max_value=pages, value=1, step=1,
            key=f"{database_name}_page"
        )
        offset = (page_number - 1) * page_size
        rows = (
            pg_fetch_page(offset, page_size)
            if database_name == "PostgreSQL"
            else mongo_fetch_page(offset, page_size)
        )
        st.metric("Total records", total)

    render_table(rows, database_name)

    if rows:
        options = [row.get("Transaction_ID", "") for row in rows]
        selected = st.selectbox(
            "Select a transaction to view full details",
            options,
            key=f"{database_name}_selected",
        )
        if selected:
            record = (
                pg_find_one(selected)
                if database_name == "PostgreSQL"
                else mongo_find_one(selected)
            )
            if record:
                render_record(record, database_name)


def browse_all():
    st.subheader("Browse all databases")
    st.write("Records are de-duplicated by Transaction_ID. Shared records are shown once.")

    search_id = st.text_input(
        "Search Transaction ID",
        key="all_search",
        placeholder="e.g. T02016694",
    ).strip() or None

    if search_id:
        results = combined_search(search_id)
        if not results:
            st.warning("Transaction ID was not found in either database.")
            return
        result = results[0]
        render_table([result["record"]], result["location"])
        render_record(result["record"], result["location"])
        return

    page_size = st.selectbox(
        "Records per page", PAGE_SIZE_OPTIONS, index=1, key="all_page_size"
    )
    # Cache only within this Streamlit session; refresh button clears it.
    if st.button("Refresh combined data"):
        st.session_state.pop("combined_cache", None)

    if "combined_cache" not in st.session_state:
        with st.spinner("Reading records from both databases..."):
            rows, total = combined_page(0, 100000)
            st.session_state["combined_cache"] = (rows, total)

    all_rows, total = st.session_state["combined_cache"]
    pages = max(1, (total + page_size - 1) // page_size)
    page_number = st.number_input(
        "Page", min_value=1, max_value=pages, value=1, step=1, key="all_page"
    )
    page_rows = all_rows[(page_number - 1) * page_size:page_number * page_size]

    counts = {
        "PostgreSQL only": sum(r["location"] == "PostgreSQL only" for r in all_rows),
        "MongoDB only": sum(r["location"] == "MongoDB only" for r in all_rows),
        "BOTH": sum(r["location"] == "BOTH" for r in all_rows),
    }
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Unique transactions", total)
    c2.metric("PostgreSQL only", counts["PostgreSQL only"])
    c3.metric("MongoDB only", counts["MongoDB only"])
    c4.metric("In both", counts["BOTH"])

    display_rows = []
    for item in page_rows:
        row = dict(item["record"])
        row["Database location"] = item["location"]
        display_rows.append(row)

    render_table(display_rows, "Combined view")

    if page_rows:
        labels = [
            f'{item["record"].get("Transaction_ID", "Unknown")} — {item["location"]}'
            for item in page_rows
        ]
        selected_label = st.selectbox(
            "Select a transaction to view full details",
            labels,
            key="all_selected",
        )
        selected_index = labels.index(selected_label)
        item = page_rows[selected_index]
        render_record(item["record"], item["location"])


def main():
    st.title("📊 Sales Transaction Browser")
    st.write("Browse and inspect sales transactions stored in PostgreSQL and MongoDB.")

    with st.sidebar:
        st.header("Navigation")
        page = st.radio(
            "Choose a database view",
            ["Dashboard", "PostgreSQL", "MongoDB", "All databases"],
        )
        st.divider()
        st.caption("Database configuration")
        st.code(f"PostgreSQL: {PG_SCHEMA}.{PG_TABLE}\nMongoDB: {MONGO_DATABASE}.{MONGO_COLLECTION}")
        if st.button("Check database connections", use_container_width=True):
            statuses, errors = check_connections()
            for name, connected in statuses.items():
                if connected:
                    st.success(f"{name}: connected")
                else:
                    st.error(f"{name}: connection failed")
                    st.caption(errors.get(name, "Unknown error"))

    if page == "Dashboard":
        st.subheader("Connection overview")
        statuses, errors = check_connections()
        col1, col2 = st.columns(2)
        for col, name in [(col1, "PostgreSQL"), (col2, "MongoDB")]:
            with col:
                if statuses[name]:
                    st.success(f"{name} connected")
                else:
                    st.error(f"{name} connection failed")
                    st.caption(errors.get(name, "Check connection settings."))

        if all(statuses.values()):
            try:
                pg_total = pg_count()
                mongo_total = mongo_count()
                c1, c2, c3 = st.columns(3)
                c1.metric("PostgreSQL records", f"{pg_total:,}")
                c2.metric("MongoDB records", f"{mongo_total:,}")
                c3.metric("Combined unique records", "Available in All databases")
            except Exception as exc:
                st.error(f"Could not read database counts: {exc}")

        st.info(
            "Choose PostgreSQL or MongoDB in the sidebar to browse that database "
            "individually. Choose All databases to see a de-duplicated combined view."
        )
        st.caption("This first interface version is read-only. Editing and replication will be added next.")

    elif page == "PostgreSQL":
        try:
            browse_single_database("PostgreSQL")
        except Exception as exc:
            st.error(f"PostgreSQL error: {exc}")
            st.info("Check PG_DSN, schema/table names, and that PostgreSQL is running.")

    elif page == "MongoDB":
        try:
            browse_single_database("MongoDB")
        except Exception as exc:
            st.error(f"MongoDB error: {exc}")
            st.info("Check MONGO_URI, database/collection names, and Atlas network access.")

    elif page == "All databases":
        try:
            browse_all()
        except Exception as exc:
            st.error(f"Combined browsing error: {exc}")
            st.info("Check that both database connections are configured and available.")


if __name__ == "__main__":
    main()
