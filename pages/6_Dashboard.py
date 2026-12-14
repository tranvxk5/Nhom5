import os

import plotly.express as px
import streamlit as st

from db.database import BASE_DIR
from services import equipment as E, kpi as K, quality as Q
from ui import require_role, show_error, sidebar


st.set_page_config(page_title="Dashboard", layout="wide")

sidebar()
require_role("Quản đốc")

st.title("M7 Dashboard KPI")
st.caption("Tổng hợp hiệu suất sản xuất, chất lượng, thiết bị (OEE) và xuất báo cáo ERP.")

# ==================================================
# 1. CÁC CHỈ SỐ KPI CHÍNH
# ==================================================
try:
    k = K.kpi_summary()

    c = st.columns(4)
    thanh_pham_dat = k.get("thanh_pham_dat", 0)
    ty_le_loi = k.get("ty_le_loi")
    ty_le_dung_han = k.get("ty_le_dung_han")
    lead_time_tb = k.get("lead_time_tb_phut")

    c[0].metric(
        "Thành phẩm đạt",
        "-" if thanh_pham_dat is None else thanh_pham_dat,
    )
    c[1].metric(
        "Tỷ lệ lỗi",
        "-" if ty_le_loi is None else f"{ty_le_loi:.1%}",
    )
    c[2].metric(
        "Giao đúng hạn",
        "-" if ty_le_dung_han is None else f"{ty_le_dung_han:.0%}",
    )
    c[3].metric(
        "Lead time TB (giờ)",
        "-" if lead_time_tb is None else f"{lead_time_tb / 60:.1f}",
    )

    st.divider()

    # ==================================================
    # 2. BIỂU ĐỒ LỆNH THEO TRẠNG THÁI & OEE THEO TRẠM
    # ==================================================
    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Số lệnh theo trạng thái")
        lenh_trang_thai = k.get("lenh_theo_trang_thai")
        if lenh_trang_thai:
            st.bar_chart(lenh_trang_thai, use_container_width=True)
        else:
            st.info("Chưa có dữ liệu lệnh sản xuất theo trạng thái.")

    with col_right:
        st.subheader("OEE theo trạm")
        tu, den = E.production_window()
        if tu and den:
            oee_df = E.oee_all(tu, den)
            if oee_df is not None and not oee_df.empty:
                fig_oee = px.bar(
                    oee_df,
                    x="ma_tram",
                    y="OEE",
                    range_y=[0, 1],
                    labels={"ma_tram": "Trạm", "OEE": "OEE"},
                )
                fig_oee.update_layout(yaxis_tickformat=".0%")
                st.plotly_chart(fig_oee, use_container_width=True)
            else:
                st.info("Chưa có dữ liệu OEE trong khoảng thời gian sản xuất.")
        else:
            st.info("Chưa có dữ liệu sản xuất để tính OEE.")

except Exception as exc:
    show_error(exc)

st.divider()

# ==================================================
# 3. TỶ LỆ LỖI THEO TRẠM & KẾT QUẢ TỪNG LỆNH
# ==================================================
st.subheader("Tỷ lệ lỗi theo trạm")
try:
    defect_df = Q.defect_rate_by_station()
    if defect_df is not None and not defect_df.empty:
        st.dataframe(defect_df, use_container_width=True, hide_index=True)
    else:
        st.info("Chưa có dữ liệu tỷ lệ lỗi theo trạm.")
except Exception as exc:
    show_error(exc)

st.subheader("Kết quả từng lệnh")
try:
    res = K.order_results()
    if res is not None and not res.empty:
        st.dataframe(res, use_container_width=True, hide_index=True)
    else:
        st.info("Chưa có dữ liệu kết quả lệnh sản xuất.")
except Exception as exc:
    show_error(exc)

# ==================================================
# 4. XUẤT BÁO CÁO VỀ ERP
# ==================================================
st.divider()
if st.button("Xuất báo cáo về ERP (CSV)", type="primary"):
    try:
        erp_dir = os.path.join(BASE_DIR, "data")
        os.makedirs(erp_dir, exist_ok=True)
        path = os.path.join(erp_dir, "bao_cao_erp.csv")
        K.export_erp_report(path)
        st.success(f"Đã xuất báo cáo ERP thành công: {path}")
    except Exception as exc:
        show_error(exc)