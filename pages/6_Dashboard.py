"""Trang 6: M7 Dashboard điều hành & Xuất báo cáo ERP."""
import os
import pandas as pd
import streamlit as st

from db.database import query_df
from services import equipment as E
from services import kpi as K
from services import quality as Q
from ui import require_role, show_error, sidebar

st.set_page_config(page_title="M7 Dashboard điều hành", layout="wide")
sidebar()
require_role("Quản đốc", "Kế hoạch viên")

st.title("M7 Dashboard Điều hành Sản xuất & Tích hợp ERP (CD05)")

# 1. Thẻ chỉ số KPI tổng quan
try:
    summary = K.kpi_summary()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Thành phẩm đạt", f"{summary['thanh_pham_dat']:,}")
    c2.metric("Tỷ lệ lỗi toàn tuyến", f"{summary['ty_le_loi']:.2%}")
    c3.metric("Tỷ lệ đúng hạn (OTD)", f"{summary['ty_le_dung_han']:.1%}")
    c4.metric("Lead time trung bình", f"{summary['lead_time_tb_phut']:,.1f} phút")
except Exception as e:
    show_error(e)

st.markdown("---")

# 2. Biểu đồ tình trạng lệnh & Tỷ lệ lỗi theo trạm
col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Phân bố lệnh sản xuất theo trạng thái")
    tt_dict = summary.get("lenh_theo_trang_thai", {}) if "summary" in locals() else {}
    if not tt_dict:
        st.info("Chưa có lệnh sản xuất nào trong hệ thống.")
    else:
        df_tt = pd.DataFrame({
            "Trạng thái": list(tt_dict.keys()),
            "Số lệnh": list(tt_dict.values())
        })
        st.bar_chart(df_tt, x="Trạng thái", y="Số lệnh")

with col_right:
    st.subheader("Tỷ lệ phế phẩm theo từng trạm (T1 → T5)")
    try:
        df_err = Q.defect_rate_by_station()
        if df_err.empty or df_err["tong_san_luong"].sum() == 0:
            st.info("Chưa có dữ liệu sản lượng hoàn thành tại các trạm.")
        else:
            df_err["Tỷ lệ lỗi (%)"] = (df_err["ty_le_loi"] * 100.0).round(2)
            st.bar_chart(df_err, x="ma_tram", y="Tỷ lệ lỗi (%)")
    except Exception as e:
        show_error(e)

st.markdown("---")

# 3. Kết quả hoàn thành đơn hàng & Lead time
st.subheader("Báo cáo tiến độ & Lead time các lệnh đã hoàn thành")
try:
    df_res = K.order_results()
    if df_res.empty:
        st.info("Chưa có lệnh sản xuất nào hoàn thành qua cả 5 trạm.")
    else:
        st.dataframe(df_res, use_container_width=True, hide_index=True)
except Exception as e:
    show_error(e)

# 4. Tổng hợp tiêu hao vật tư & Xuất báo cáo ERP
st.markdown("---")
st.subheader("Xuất báo cáo sản lượng & tiêu hao vật tư về ERP")

c_exp1, c_exp2 = st.columns([2, 1])
export_path = c_exp1.text_input("Đường dẫn file xuất CSV trên máy chủ", value="data/erp_export_cd05.csv")

if c_exp2.button("Xuất file báo cáo ERP", type="primary", use_container_width=True):
    try:
        df_erp = K.export_erp_report(export_path)
        st.success(f"Đã xuất thành công báo cáo gồm **{len(df_erp)}** lệnh ra file `{export_path}`!")
        st.dataframe(df_erp, use_container_width=True, hide_index=True)

        csv_bytes = df_erp.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button(
            label="Tải trực tiếp file CSV về máy",
            data=csv_bytes,
            file_name=os.path.basename(export_path),
            mime="text/csv",
        )
    except Exception as e:
        show_error(e)