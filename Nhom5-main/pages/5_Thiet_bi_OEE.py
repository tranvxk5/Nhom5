"""Trang 5: M6 Thiết bị, dừng máy và chỉ số OEE."""
import streamlit as st

from db.database import query_df
from services import equipment as E
from services.common import now_str
from ui import require_role, show_error, sidebar

st.set_page_config(page_title="M6 Thiết bị & OEE", layout="wide")
sidebar()
require_role("Tổ trưởng ca", "Quản đốc")

st.title("M6 Quản lý thiết bị, Dừng máy & Hiệu suất OEE (CD05)")

tab1, tab2, tab3 = st.tabs([
    "1. Chỉ số OEE dây chuyền (A × P × Q)",
    "2. Ghi nhận dừng máy & Bảo trì",
    "3. Thống kê dừng máy & Danh mục thiết bị"
])

# ==================== TAB 1: CHỈ SỐ OEE ====================
with tab1:
    st.subheader("Đánh giá hiệu suất thiết bị tổng thể (OEE) 5 trạm")
    w_start, w_end = E.production_window()
    default_tu = w_start or "2026-11-10 06:00:00"
    default_den = w_end or "2026-11-10 22:00:00"

    c1, c2 = st.columns(2)
    tu = c1.text_input("Từ thời điểm", value=default_tu)
    den = c2.text_input("Đến thời điểm", value=default_den)

    try:
        df_oee = E.oee_all(tu, den)
        if df_oee.empty:
            st.info("Chưa có dữ liệu trạm sản xuất.")
        else:
            disp = df_oee.copy()
            for col in ["A", "P", "Q", "OEE"]:
                disp[f"{col}_pct"] = (disp[col] * 100.0).round(2)

            st.dataframe(
                disp[["ma_tram", "thoi_gian_kh", "dung_khong_kh", "thoi_gian_chay",
                      "san_luong", "so_dat", "A_pct", "P_pct", "Q_pct", "OEE_pct"]].style.format(
                    {"A_pct": "{:.2f}%", "P_pct": "{:.2f}%", "Q_pct": "{:.2f}%", "OEE_pct": "{:.2f}%"}
                ),
                use_container_width=True,
                hide_index=True,
            )

            st.bar_chart(disp, x="ma_tram", y="OEE_pct")

            # Phân tích nút thắt cổ chai T2 (Chiết rót) cho chủ đề CD05
            t2_row = disp[disp["ma_tram"] == "T2"]
            if not t2_row.empty and t2_row.iloc[0]["san_luong"] > 0:
                oee_t2 = t2_row.iloc[0]["OEE_pct"]
                st.info(
                    f"**Phân tích dây chuyền CD05:** Trạm **T2 (Chiết rót)** là nút thắt cổ chai quyết định nhịp độ toàn tuyến. "
                    f"OEE hiện tại của T2 đạt **{oee_t2:.2f}%**."
                )
    except Exception as e:
        show_error(e)

# ==================== TAB 2: GHI NHẬN DỪNG MÁY ====================
with tab2:
    c_form, c_list = st.columns([1, 1.3])

    with c_form:
        st.subheader("Phiếu ghi nhận dừng máy")
        df_tb = query_df("""
            SELECT tb.ma_tb, tb.ten_tb, tb.ma_tram, t.ten_tram
            FROM thiet_bi tb
            JOIN tram t ON t.ma_tram = tb.ma_tram
            ORDER BY t.thu_tu_tren_day_chuyen, tb.ma_tb
        """)
        df_nn = query_df("SELECT ma_nguyen_nhan, ten, nhom, anh_huong_oee FROM nguyen_nhan_dung ORDER BY ma_nguyen_nhan")
        df_lsx = query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY ma_lsx DESC")

        tb_map = {r["ma_tb"]: f"{r['ma_tb']} – {r['ten_tb']} ({r['ma_tram']})" for _, r in df_tb.iterrows()}
        ma_tb = st.selectbox("Thiết bị", list(tb_map.keys()), format_func=lambda k: tb_map[k])

        nn_map = {
            r["ma_nguyen_nhan"]: f"{r['ma_nguyen_nhan']} – {r['ten']} [{r['nhom']} / {r['anh_huong_oee']}]"
            for _, r in df_nn.iterrows()
        }
        ma_nn = st.selectbox("Nguyên nhân dừng", list(nn_map.keys()), format_func=lambda k: nn_map[k])

        lsx_opts = [None] + df_lsx["ma_lsx"].tolist()
        ma_lsx = st.selectbox("Lệnh sản xuất liên quan (nếu có)", lsx_opts)

        bat_dau = st.text_input("Thời điểm bắt đầu dừng", value=now_str())
        ket_thuc = st.text_input("Thời điểm kết thúc dừng", value=now_str())
        ghi_chu = st.text_input("Ghi chú sự cố / xử lý")

        if st.button("Lưu phiếu dừng máy", type="primary", use_container_width=True):
            try:
                E.record_downtime(ma_tb, bat_dau, ket_thuc, ma_nn, ma_lsx=ma_lsx, ghi_chu=ghi_chu or None)
                st.success(f"Đã ghi nhận dừng thiết bị **{ma_tb}** ({ma_nn}).")
                st.rerun()
            except Exception as e:
                show_error(e)

    with c_list:
        st.subheader("Nhật ký dừng máy gần đây")
        df_dm_hist = query_df("""
            SELECT dm.id, dm.ma_tb, tb.ma_tram, dm.ma_lsx,
                   dm.thoi_diem_bat_dau, dm.thoi_diem_ket_thuc,
                   dm.ma_nguyen_nhan, nn.ten AS nguyen_nhan, dm.ghi_chu
            FROM dung_may dm
            JOIN thiet_bi tb ON tb.ma_tb = dm.ma_tb
            JOIN nguyen_nhan_dung nn ON nn.ma_nguyen_nhan = dm.ma_nguyen_nhan
            ORDER BY dm.id DESC
        """)
        st.dataframe(df_dm_hist, use_container_width=True, hide_index=True)

# ==================== TAB 3: THỐNG KÊ & THIẾT BỊ ====================
with tab3:
    st.subheader("Tổng hợp thời gian dừng theo trạm và nguyên nhân")
    try:
        df_sum = E.downtime_summary()
        if df_sum.empty:
            st.info("Chưa có dữ liệu dừng máy.")
        else:
            st.dataframe(
                df_sum.style.format({"tong_phut": "{:,.1f}"}),
                use_container_width=True,
                hide_index=True,
            )
    except Exception as e:
        show_error(e)

    st.subheader("Danh mục thiết bị trên dây chuyền CD05")
    df_tb_all = query_df("SELECT * FROM thiet_bi ORDER BY ma_tram, ma_tb")
    st.dataframe(df_tb_all, use_container_width=True, hide_index=True)