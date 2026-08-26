from pathlib import Path

import pandas as pd
import streamlit as st

from app.adapters.csv_adapter import FourSellerCsvAdapter
from app.demo_service import parse_catalog_bytes, process_demo_orders


st.set_page_config(
    page_title="4Seller order manager demo",
    page_icon=":material/local_shipping:",
    layout="wide",
)

st.session_state.setdefault("demo_ledger", {})
st.session_state.setdefault("result_rows", [])
st.session_state.setdefault("last_summary", None)

st.title("4Seller order manager")
st.caption("Demo cloud cho đơn Temu US qua 4Seller — không kết nối trực tiếp Temu, không gửi lệnh tới máy in thật.")

with st.sidebar:
    st.header("Dữ liệu test")
    source_mode = st.segmented_control(
        "Nguồn dữ liệu",
        ["Dùng sample", "Upload CSV"],
        default="Dùng sample",
        key="source_mode",
    )
    order_upload = None
    catalog_upload = None
    if source_mode == "Upload CSV":
        order_upload = st.file_uploader(
            "4Seller order export", type=["csv"], key="orders_upload",
            help="Mỗi item là một dòng; dùng schema trong samples/4seller_orders.csv.",
        )
        catalog_upload = st.file_uploader(
            "Product catalog", type=["csv"], key="catalog_upload",
            help="Các cột: SKU, Original Title, Image URL, Aliases.",
        )

    st.divider()
    st.metric("Order trong session ledger", len(st.session_state.demo_ledger), border=True)
    if st.button("Reset demo ledger", icon=":material/restart_alt:", width="stretch"):
        st.session_state.demo_ledger = {}
        st.session_state.result_rows = []
        st.session_state.last_summary = None
        st.rerun()

with st.container(border=True):
    st.subheader("Chạy thử một batch")
    st.info(
        "Cloud không truy cập được máy in USB của Windows. Tùy chọn xác nhận dưới đây chỉ mô phỏng "
        "print receipt để kiểm tra state machine; không tải hoặc in label thật.",
        icon=":material/cloud_off:",
    )
    with st.form("run_demo_form", border=False):
        simulate_print = st.checkbox(
            "Mô phỏng máy in xác nhận thành công",
            value=False,
            help="Bật để order đủ match có thể lên DONE trong bản demo.",
        )
        submitted = st.form_submit_button(
            "Xử lý batch", type="primary", icon=":material/play_arrow:"
        )

if submitted:
    try:
        if source_mode == "Dùng sample":
            orders_content = Path("samples/4seller_orders.csv").read_bytes()
            catalog_content = Path("samples/catalog.csv").read_bytes()
        else:
            if order_upload is None or catalog_upload is None:
                raise ValueError("Hãy upload đủ order export và product catalog")
            orders_content = order_upload.getvalue()
            catalog_content = catalog_upload.getvalue()

        orders = FourSellerCsvAdapter.parse_bytes(orders_content)
        catalog = parse_catalog_bytes(catalog_content)
        result_rows, summary = process_demo_orders(
            orders, catalog, simulate_print, st.session_state.demo_ledger
        )
        st.session_state.result_rows = result_rows
        st.session_state.last_summary = summary
        st.success("Đã xử lý batch. Chạy lại cùng file để xem chống trùng hoạt động.")
    except Exception as exc:
        st.error(f"Không thể xử lý: {type(exc).__name__}: {exc}")

summary = st.session_state.last_summary
if summary:
    with st.container(horizontal=True):
        st.metric("Fetched", summary["fetched"], border=True)
        st.metric("Done", summary["done"], border=True)
        st.metric("Review", summary["review"], border=True)
        st.metric("Error", summary["error"], border=True)
        st.metric("Skipped duplicate", summary["skipped"], border=True)

rows = st.session_state.result_rows
if rows:
    result_df = pd.DataFrame(rows)
    with st.container(border=True):
        st.subheader("Kết quả xử lý")
        available_statuses = sorted(result_df["Status"].unique().tolist())
        selected_statuses = st.pills(
            "Lọc trạng thái", available_statuses,
            default=available_statuses, selection_mode="multi",
        )
        filtered_df = result_df[
            result_df["Status"].isin(selected_statuses or available_statuses)
        ]
        st.dataframe(
            filtered_df,
            hide_index=True,
            column_config={
                "Item Price": st.column_config.NumberColumn("Item price", format="$%.2f"),
                "Order Price": st.column_config.NumberColumn("Order price", format="$%.2f"),
                "Image URL": st.column_config.ImageColumn("Product image"),
                "Match Confidence": st.column_config.ProgressColumn(
                    "Match confidence", min_value=0.0, max_value=100.0, format="%.0f%%"
                ),
            },
        )
        st.download_button(
            "Tải kết quả CSV",
            data=result_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="processed_orders_demo.csv",
            mime="text/csv",
            icon=":material/download:",
        )

with st.expander("Schema file upload"):
    st.markdown(
        "**Order export:** `order_id, shop_id, sku, quantity, item_price, order_price, "
        "currency, item_title, label_url`\n\n"
        "**Catalog:** `SKU, Original Title, Image URL, Aliases`"
    )
