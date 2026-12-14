"""Trang 3: M3 Theo dõi WIP, truy xuất và M4 Thu thập dữ liệu công đoạn."""
import streamlit as st

from db.database import fetch_one, query_df
from services import execution as X
from services import planning as P
from services.common import now_str
from ui import require_role, show_error, sidebar

st.set_page_config(page_title="M3 & M4 Thực thi WIP", layout="wide")
sidebar()
require_role("Tổ trưởng ca", "Công nhân vận hành")

st.title("M3 Theo dõi WIP, Truy xuất & M4 Thu thập dữ liệu công đoạn")

tab1, tab2, tab3 = st.tabs([
    "1. Bảng theo dõi WIP hiện trường",
    "2. Ghi nhận công đoạn (Bắt đầu / Kết thúc)",
    "3. Truy xuất nguồn gốc (Phả hệ lệnh & Lô vật tư)"
])

# ==================== TAB 1: BẢNG WIP ====================
with tab1:
    st.subheader("Tình trạng sản phẩm dở dang (WIP) trên dây chuyền 5 trạm")
    try:
        df_wip = X.wip_status()
        if df_wip.empty:
            st.info("Hiện không có lệnh sản xuất nào đang 'Đã phát lệnh' hoặc 'Đang sản xuất'.")
        else:
            st.dataframe(df_wip, use_container_width=True, hide_index=True)
    except Exception as e:
        show_error(e)

# ==================== TAB 2: THU THẬP DỮ LIỆU CÔNG ĐOẠN ====================
with tab2:
    col_start, col_finish = st.columns(2)

    with col_start:
        st.subheader("Bắt đầu công đoạn")
        df_active = query_df(
            """SELECT ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach, trang_thai
               FROM lenh_san_xuat
               WHERE trang_thai IN (?, ?)
               ORDER BY ma_lsx""",
            (P.DA_PHAT_LENH, P.DANG_SX),
        )
        if df_active.empty:
            st.info("Chưa có lệnh nào ở trạng thái 'Đã phát lệnh' để bắt đầu.")
        else:
            lsx_s = st.selectbox("Chọn lệnh sản xuất", df_active["ma_lsx"].tolist(), key="sel_lsx_start")
            nxt_tram = X.next_station(lsx_s)
            lsx_info = df_active[df_active["ma_lsx"] == lsx_s].iloc[0]
            all_trams = X.stations_in_order(lsx_info["ma_san_pham"])
            default_idx = all_trams.index(nxt_tram) if nxt_tram in all_trams else 0

            tram_s = st.selectbox("Trạm thực hiện", all_trams, index=default_idx, key="sel_tram_start")
            if nxt_tram:
                st.caption(f"Trạm kế tiếp hợp lệ theo quy trình: **{nxt_tram}** | Đầu vào dự kiến: **{X.input_quantity(lsx_s, nxt_tram)}**")

            df_nv = query_df("SELECT ma_nv, ho_ten, ma_ca FROM nhan_vien WHERE vai_tro = 'công nhân' ORDER BY ma_nv")
            nv_map = {None: "Tự động theo bảng phân công"}
            for _, r in df_nv.iterrows():
                nv_map[r["ma_nv"]] = f"{r['ma_nv']} - {r['ho_ten']} ({r['ma_ca']})"
            nv_s = st.selectbox("Công nhân vận hành", list(nv_map.keys()), format_func=lambda k: nv_map[k])
            ts_s = st.text_input("Thời điểm bắt đầu", value=now_str(), key="ts_start")

            if st.button("Bắt đầu công đoạn", type="primary", use_container_width=True):
                try:
                    log_id = X.start_operation(lsx_s, tram_s, ts=ts_s, ma_nv=nv_s)
                    st.success(f"Đã ghi nhận bắt đầu trạm **{tram_s}** cho lệnh **{lsx_s}** (Mã nhật ký: {log_id}).")
                    st.rerun()
                except Exception as e:
                    show_error(e)

    with col_finish:
        st.subheader("Kết thúc công đoạn")
        df_running = query_df(
            """SELECT nk.id, nk.ma_lsx, nk.ma_tram, t.ten_tram, nk.thoi_diem_bat_dau
               FROM nhat_ky_cong_doan nk
               JOIN tram t ON t.ma_tram = nk.ma_tram
               WHERE nk.thoi_diem_ket_thuc IS NULL
               ORDER BY nk.id"""
        )
        if df_running.empty:
            st.info("Không có công đoạn nào đang chạy chờ kết thúc.")
        else:
            run_map = {
                int(r["id"]): f"ID {r['id']} | {r['ma_lsx']} – Trạm {r['ma_tram']} ({r['ten_tram']}) | Bắt đầu: {r['thoi_diem_bat_dau']}"
                for _, r in df_running.iterrows()
            }
            sel_log = st.selectbox("Chọn công đoạn đang chạy", list(run_map.keys()), format_func=lambda k: run_map[k])
            row_log = df_running[df_running["id"] == sel_log].iloc[0]
            qty_in = X.input_quantity(row_log["ma_lsx"], row_log["ma_tram"])
            st.caption(f"Số lượng đầu vào trạm **{row_log['ma_tram']}**: **{qty_in}**")

            so_dat = st.number_input("Số lượng đạt", min_value=0, max_value=int(qty_in), value=int(qty_in))
            so_loi = st.number_input("Số lượng lỗi", min_value=0, max_value=int(qty_in), value=0)
            ts_f = st.text_input("Thời điểm kết thúc", value=now_str(), key="ts_finish")

            if st.button("Kết thúc công đoạn", type="primary", use_container_width=True):
                try:
                    X.finish_operation(sel_log, int(so_dat), int(so_loi), ts=ts_f)
                    st.success(f"Đã kết thúc công đoạn ID {sel_log} (Đạt: {so_dat}, Lỗi: {so_loi}).")
                    st.rerun()
                except Exception as e:
                    show_error(e)

# ==================== TAB 3: TRUY XUẤT NGUỒN GỐC ====================
with tab3:
    c_tr1, c_tr2 = st.columns(2)

    with c_tr1:
        st.subheader("Truy xuất xuôi theo Lệnh sản xuất")
        df_all_lsx = query_df("SELECT ma_lsx, ma_dh, ma_san_pham, trang_thai FROM lenh_san_xuat ORDER BY ma_lsx DESC")
        if df_all_lsx.empty:
            st.info("Chưa có lệnh sản xuất nào.")
        else:
            lsx_tr = st.selectbox("Chọn lệnh sản xuất", df_all_lsx["ma_lsx"].tolist(), key="tr_lsx")
            data_tr = X.trace_order(lsx_tr)
            if data_tr["lenh"]:
                st.write(
                    f"**Khách hàng:** {data_tr['lenh']['ten_kh']} | **Sản phẩm:** {data_tr['lenh']['ten_san_pham']} | "
                    f"**Trạng thái:** {data_tr['lenh']['trang_thai']}"
                )
            st.markdown("**1. Nhật ký các công đoạn đã qua:**")
            st.dataframe(data_tr["cong_doan"], use_container_width=True, hide_index=True)
            st.markdown("**2. Các lô vật tư đã xuất (FIFO):**")
            st.dataframe(data_tr["vat_tu"], use_container_width=True, hide_index=True)
            st.markdown("**3. Lịch sử kiểm tra chất lượng (QC):**")
            st.dataframe(data_tr["kiem_tra"], use_container_width=True, hide_index=True)
            st.markdown("**4. Sự cố dừng máy liên quan:**")
            st.dataframe(data_tr["dung_may"], use_container_width=True, hide_index=True)

    with c_tr2:
        st.subheader("Truy xuất ngược theo Lô vật tư")
        df_lots = query_df(
            """SELECT lo.ma_lo, lo.ma_vat_tu, vt.ten_vat_tu, lo.ngay_nhap, lo.so_luong_con
               FROM lo_vat_tu lo
               JOIN vat_tu vt ON vt.ma_vat_tu = lo.ma_vat_tu
               ORDER BY lo.ngay_nhap, lo.ma_lo"""
        )
        if df_lots.empty:
            st.info("Chưa có dữ liệu lô vật tư.")
        else:
            lot_map = {
                r["ma_lo"]: f"{r['ma_lo']} – {r['ten_vat_tu']} (Nhập: {r['ngay_nhap']}, Còn: {r['so_luong_con']})"
                for _, r in df_lots.iterrows()
            }
            sel_lot = st.selectbox("Chọn mã lô vật tư", list(lot_map.keys()), format_func=lambda k: lot_map[k])
            df_used = X.trace_lot(sel_lot)
            if df_used.empty:
                st.info(f"Lô **{sel_lot}** chưa được xuất sử dụng cho lệnh sản xuất nào.")
            else:
                st.dataframe(df_used, use_container_width=True, hide_index=True)