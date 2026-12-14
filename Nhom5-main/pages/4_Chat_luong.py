"""Trang 4: M5 Quản lý chất lượng (QC)."""
import streamlit as st

from db.database import query_df
from services import quality as Q
from services.common import now_str
from ui import require_role, show_error, sidebar

st.set_page_config(page_title="M5 Quản lý chất lượng", layout="wide")
sidebar()
require_role("Nhân viên QC", "Tổ trưởng ca")

st.title("M5 Quản lý chất lượng & Kiểm soát phế phẩm (CD05)")

# 1. Cảnh báo chất lượng theo trạm
try:
    df_alerts = Q.quality_alerts(threshold=0.05)
    if not df_alerts.empty:
        st.error(
            f"CẢNH BÁO CHẤT LƯỢNG: Có {len(df_alerts)} trạm vượt ngưỡng tỷ lệ lỗi 5%: "
            + ", ".join(f"{r['ma_tram']} ({r['ty_le_loi_pct']}%)" for _, r in df_alerts.iterrows())
        )
except Exception as e:
    show_error(e)

tab1, tab2, tab3 = st.tabs([
    "1. Ghi nhận kiểm tra chất lượng (QC)",
    "2. Phân tích Pareto lỗi",
    "3. Tỷ lệ lỗi theo trạm & Tiêu chuẩn kiểm tra"
])

# ==================== TAB 1: GHI NHẬN KIỂM TRA QC ====================
with tab1:
    c_form, c_hist = st.columns([1, 1.3])

    with c_form:
        st.subheader("Phiếu kiểm tra mẫu công đoạn")
        df_lsx = query_df("SELECT ma_lsx, ma_san_pham, trang_thai FROM lenh_san_xuat ORDER BY ma_lsx DESC")
        df_tram = query_df("SELECT ma_tram, ten_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")
        df_loi = query_df("SELECT ma_loi, ten_loi, ma_tram_phat_sinh, muc_do FROM ma_loi ORDER BY ma_loi")
        df_qc = query_df("SELECT ma_nv, ho_ten FROM nhan_vien WHERE vai_tro = 'nhân viên QC' ORDER BY ma_nv")

        if df_lsx.empty:
            st.info("Chưa có lệnh sản xuất nào để kiểm tra.")
        else:
            ma_lsx = st.selectbox("Lệnh sản xuất", df_lsx["ma_lsx"].tolist())
            tram_map = {r["ma_tram"]: f"{r['ma_tram']} – {r['ten_tram']}" for _, r in df_tram.iterrows()}
            ma_tram = st.selectbox("Trạm kiểm tra", list(tram_map.keys()), format_func=lambda k: tram_map[k])

            so_mau = st.number_input("Số mẫu kiểm tra", min_value=1, value=20)
            so_luong_loi = st.number_input("Số lượng mẫu lỗi", min_value=0, max_value=int(so_mau), value=0)
            so_dat = st.number_input("Số lượng mẫu đạt", min_value=0, max_value=int(so_mau), value=int(so_mau - so_luong_loi))

            loi_map = {None: "-- Không có lỗi --"}
            for _, r in df_loi.iterrows():
                loi_map[r["ma_loi"]] = f"{r['ma_loi']} – {r['ten_loi']} (Trạm {r['ma_tram_phat_sinh']}, {r['muc_do']})"
            ma_loi = st.selectbox("Mã lỗi (bắt buộc nếu số lỗi > 0)", list(loi_map.keys()), format_func=lambda k: loi_map[k])

            qc_map = {None: "-- Chọn nhân viên QC --"}
            for _, r in df_qc.iterrows():
                qc_map[r["ma_nv"]] = f"{r['ma_nv']} – {r['ho_ten']}"
            ma_nv_qc = st.selectbox("Nhân viên QC thực hiện", list(qc_map.keys()), format_func=lambda k: qc_map[k])
            ts = st.text_input("Thời điểm kiểm tra", value=now_str())

            if st.button("Lưu kết quả kiểm tra", type="primary", use_container_width=True):
                try:
                    Q.record_inspection(ma_lsx, ma_tram, int(so_mau), int(so_dat), ma_loi, int(so_luong_loi), ma_nv_qc, ts)
                    st.success(f"Đã lưu phiếu kiểm tra cho lệnh **{ma_lsx}** tại trạm **{ma_tram}**.")
                    st.rerun()
                except Exception as e:
                    show_error(e)

    with c_hist:
        st.subheader("Lịch sử kiểm tra chất lượng gần đây")
        df_kt = query_df("""
            SELECT kt.id, kt.ma_lsx, kt.ma_tram, kt.thoi_diem, kt.so_mau,
                   kt.so_dat, kt.so_luong_loi, kt.ma_loi, ml.ten_loi, kt.ket_luan
            FROM kiem_tra_chat_luong kt
            LEFT JOIN ma_loi ml ON ml.ma_loi = kt.ma_loi
            ORDER BY kt.id DESC
        """)
        st.dataframe(df_kt, use_container_width=True, hide_index=True)

# ==================== TAB 2: PHÂN TÍCH PARETO LỖI ====================
with tab2:
    st.subheader("Biểu đồ Pareto phân tích nguyên nhân lỗi (80/20)")
    try:
        df_pareto = Q.pareto_defects()
        if df_pareto.empty:
            st.info("Chưa ghi nhận dữ liệu lỗi trong các phiếu kiểm tra chất lượng.")
        else:
            st.dataframe(
                df_pareto.style.format({"ty_le_pct": "{:.2f}%", "tich_luy_pct": "{:.2f}%"}),
                use_container_width=True,
                hide_index=True,
            )
            st.bar_chart(df_pareto, x="ten_loi", y="so_luong")
    except Exception as e:
        show_error(e)

# ==================== TAB 3: TỶ LỆ LỖI & TIÊU CHUẨN ====================
with tab3:
    st.subheader("Tỷ lệ phế phẩm thực tế theo từng trạm (Nhật ký sản xuất)")
    try:
        df_st = Q.defect_rate_by_station()
        df_st_disp = df_st.copy()
        df_st_disp["ty_le_loi_pct"] = (df_st_disp["ty_le_loi"] * 100.0).round(2)
        st.dataframe(
            df_st_disp[["ma_tram", "ten_tram", "tong_dat", "tong_loi", "tong_san_luong", "ty_le_loi_pct"]].style.format(
                {"ty_le_loi_pct": "{:.2f}%"}
            ),
            use_container_width=True,
            hide_index=True,
        )
    except Exception as e:
        show_error(e)

    st.subheader("Bảng tiêu chuẩn kiểm tra chất lượng (CTQ – CD05)")
    df_tc = query_df("SELECT * FROM tieu_chuan_kiem_tra ORDER BY ma_san_pham, ma_tram")
    st.dataframe(df_tc, use_container_width=True, hide_index=True)