"""Trang 2: M2 Lập kế hoạch và điều độ sản xuất."""
from datetime import date
import pandas as pd
import streamlit as st

from db.database import query_df
from services import planning as P
from ui import require_role, show_error, sidebar

st.set_page_config(page_title="M2 Điều độ sản xuất", layout="wide")
sidebar()
require_role("Kế hoạch viên", "Tổ trưởng ca")

st.title("M2 Lập kế hoạch & Điều độ sản xuất (CD05)")

tab1, tab2, tab3 = st.tabs([
    "1. Đơn hàng & Lệnh sản xuất (BOM)",
    "2. Lập lịch Flow Shop & Biểu đồ Gantt",
    "3. Phân công nhân sự & Phát lệnh"
])

# ==================== TAB 1: TẠO LỆNH & KIỂM TRA VẬT TƯ ====================
with tab1:
    col_left, col_right = st.columns([1.2, 1])

    with col_left:
        st.subheader("Đơn hàng chờ lập lệnh")
        df_dh = query_df("""
            SELECT d.ma_dh, k.ten_kh, d.ma_san_pham, s.ten_san_pham,
                   d.so_luong, d.ngay_dat, d.ngay_giao, d.trang_thai
            FROM don_hang d
            JOIN khach_hang k ON k.ma_kh = d.ma_kh
            JOIN san_pham s ON s.ma_san_pham = d.ma_san_pham
            ORDER BY d.ngay_giao, d.ma_dh
        """)
        st.dataframe(df_dh, use_container_width=True, hide_index=True)

        dh_moi = df_dh[df_dh["trang_thai"] == "mới"]["ma_dh"].tolist()
        if dh_moi:
            c_sel, c_btn = st.columns([2, 1])
            chon_dh = c_sel.selectbox("Chọn đơn hàng 'mới' để phát hành LSX", dh_moi)
            if c_btn.button("Tạo lệnh sản xuất", type="primary", use_container_width=True):
                try:
                    ma_lsx = P.create_work_order(chon_dh)
                    st.success(f"Đã tạo thành công lệnh sản xuất **{ma_lsx}** từ đơn **{chon_dh}**!")
                    st.rerun()
                except Exception as e:
                    show_error(e)
        else:
            st.info("Tất cả đơn hàng hiện tại đã được lập lệnh sản xuất.")

    with col_right:
        st.subheader("Kiểm tra định mức & Tồn kho vật tư (BOM)")
        df_lsx_all = query_df("""
            SELECT l.ma_lsx, l.ma_dh, l.ma_san_pham, l.so_luong_ke_hoach, l.trang_thai
            FROM lenh_san_xuat l
            ORDER BY l.ma_lsx DESC
        """)
        if df_lsx_all.empty:
            st.info("Chưa có lệnh sản xuất nào. Hãy tạo lệnh từ cột bên trái.")
        else:
            lsx_bom = st.selectbox("Chọn lệnh sản xuất xem nhu cầu vật tư", df_lsx_all["ma_lsx"].tolist())
            try:
                df_req = P.material_requirements(lsx_bom)
                st.dataframe(
                    df_req.style.format({"can": "{:,.2f}", "ton_kho": "{:,.2f}", "thieu": "{:,.2f}"}),
                    use_container_width=True,
                    hide_index=True,
                )
                if not df_req.empty and not df_req["du"].all():
                    st.warning("Cảnh báo: Tồn kho hiện tại chưa đủ đáp ứng toàn bộ vật tư cho lệnh này.")
                else:
                    st.success("Đủ tồn kho vật tư cho lệnh sản xuất.")
            except Exception as e:
                show_error(e)

# ==================== TAB 2: LẬP LỊCH FLOW SHOP & GANTT ====================
with tab2:
    st.subheader("So sánh quy tắc điều độ & Xếp lịch 5 trạm (T1 → T5)")

    c1, c2, c3 = st.columns([1, 1, 1])
    start_day = c1.date_input("Ngày bắt đầu sản xuất", value=date(2026, 11, 10))
    rule = c2.selectbox("Quy tắc ưu tiên", list(P.RULES.keys()), format_func=lambda k: f"{k} – {P.RULES[k]}")
    start_day_str = str(start_day)

    if c3.button("So sánh 3 quy tắc (FIFO / EDD / SPT)", use_container_width=True):
        try:
            df_cmp = P.compare_rules(start_day_str)
            st.dataframe(
                df_cmp.style.format({"makespan_phut": "{:,.1f}", "tong_tre_phut": "{:,.1f}"}),
                use_container_width=True,
                hide_index=True,
            )
        except Exception as e:
            show_error(e)

    try:
        plan, summary = P.schedule_orders(rule, start_day_str)
        if plan.empty:
            st.info("Không có lệnh nào ở trạng thái 'Mới tạo' hoặc 'Đã lập lịch' để xếp lịch.")
        else:
            st.markdown("#### Bảng tổng hợp tiến độ & Độ trễ theo lệnh")
            st.dataframe(
                summary[["ma_lsx", "ma_dh", "ma_san_pham", "so_luong", "uu_tien",
                         "hoan_thanh", "ngay_giao", "tre_phut"]].style.format({"tre_phut": "{:,.1f}"}),
                use_container_width=True,
                hide_index=True,
            )

            st.markdown("#### Biểu đồ Gantt điều độ dây chuyền 5 trạm")
            chart_df = plan.copy()
            chart_df["Bat_dau_dt"] = pd.to_datetime(chart_df["bat_dau"])
            chart_df["Ket_thuc_dt"] = pd.to_datetime(chart_df["ket_thuc"])
            chart_df["Nhan_tram"] = chart_df["ma_tram"] + " - " + chart_df["ten_cong_doan"]

            try:
                import plotly.express as px
                fig = px.timeline(
                    chart_df,
                    x_start="Bat_dau_dt",
                    x_end="Ket_thuc_dt",
                    y="Nhan_tram",
                    color="ma_lsx",
                    hover_data=["ma_dh", "ma_san_pham", "uu_tien", "bat_dau", "ket_thuc"],
                    title=f"Lịch sản xuất Flow Shop theo quy tắc {rule}",
                )
                fig.update_yaxes(autorange="reversed")
                st.plotly_chart(fig, use_container_width=True)
            except ImportError:
                st.bar_chart(chart_df, x="ma_tram", y="end_min", color="ma_lsx")

            with st.expander("Xem chi tiết mốc thời gian từng trạm"):
                st.dataframe(
                    plan[["ma_lsx", "uu_tien", "thu_tu", "ma_tram", "ten_cong_doan", "bat_dau", "ket_thuc"]],
                    use_container_width=True,
                    hide_index=True,
                )

            if st.button("Lưu lịch điều độ & Chuyển trạng thái 'Đã lập lịch'", type="primary"):
                try:
                    P.save_schedule(plan)
                    st.success("Đã lưu lịch điều độ và cập nhật trạng thái các lệnh sang 'Đã lập lịch'!")
                    st.rerun()
                except Exception as e:
                    show_error(e)
    except Exception as e:
        show_error(e)

# ==================== TAB 3: PHÂN CÔNG NHÂN SỰ & PHÁT LỆNH ====================
with tab3:
    st.subheader("Phân công công nhân vận hành & Phát lệnh xuống xưởng")

    df_lsx_pc = query_df("""
        SELECT ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach, trang_thai, bat_dau_kh, ket_thuc_kh
        FROM lenh_san_xuat
        WHERE trang_thai IN ('Mới tạo', 'Đã lập lịch', 'Đã phát lệnh')
        ORDER BY uu_tien ASC, ma_lsx ASC
    """)

    if df_lsx_pc.empty:
        st.info("Chưa có lệnh sản xuất nào cần phân công.")
    else:
        chon_lsx = st.selectbox("Chọn lệnh sản xuất cần phân công / phát lệnh", df_lsx_pc["ma_lsx"].tolist())
        info_lsx = df_lsx_pc[df_lsx_pc["ma_lsx"] == chon_lsx].iloc[0]
        st.caption(
            f"Đơn hàng: **{info_lsx['ma_dh']}** | Sản phẩm: **{info_lsx['ma_san_pham']}** | "
            f"Số lượng: **{info_lsx['so_luong_ke_hoach']}** | Trạng thái: **{info_lsx['trang_thai']}**"
        )

        col_auto1, col_auto2, col_auto3 = st.columns([1, 1, 1])
        ca_mac_dinh = col_auto1.selectbox("Ca làm việc phân công", ["CA1", "CA2"])
        ngay_pc = col_auto2.date_input("Ngày phân công", value=date(2026, 11, 10), key="ngay_pc")
        if col_auto3.button("Tự động phân công (Thạo nhất ca)", use_container_width=True):
            try:
                P.auto_assign(chon_lsx, ca_mac_dinh, str(ngay_pc))
                st.success(f"Đã tự động gán công nhân thành thạo nhất ca {ca_mac_dinh} cho 5 trạm!")
                st.rerun()
            except Exception as e:
                show_error(e)

        st.markdown("#### Phân công chi tiết từng trạm")
        rt_df = P.get_routing(info_lsx["ma_san_pham"])
        for _, r_tram in rt_df.iterrows():
            tram = r_tram["ma_tram"]
            ten_cd = r_tram["ten_cong_doan"]
            df_w = P.eligible_workers(tram)
            w_options = {
                row["ma_nv"]: f"{row['ma_nv']} - {row['ho_ten']} (Ca {row['ma_ca']}, Mức {row['muc_thanh_thao']})"
                for _, row in df_w.iterrows()
            }
            c_t, c_w, c_b = st.columns([1.2, 2, 0.8])
            c_t.markdown(f"**{tram}** – {ten_cd}")
            if w_options:
                sel_nv = c_w.selectbox(
                    f"Công nhân trạm {tram}",
                    list(w_options.keys()),
                    format_func=lambda k: w_options[k],
                    key=f"nv_{chon_lsx}_{tram}",
                    label_visibility="collapsed",
                )
                if c_b.button("Gán", key=f"btn_{chon_lsx}_{tram}", use_container_width=True):
                    try:
                        P.assign_worker(chon_lsx, tram, sel_nv, ca_mac_dinh, str(ngay_pc))
                        st.success(f"Đã gán {sel_nv} cho trạm {tram}")
                        st.rerun()
                    except Exception as e:
                        show_error(e)
            else:
                c_w.warning(f"Không có công nhân đạt kỹ năng ở trạm {tram}")

        st.markdown("#### Bảng phân công hiện tại của lệnh")
        df_pc_cur = query_df("""
            SELECT p.ma_tram, t.ten_tram, p.ma_nv, n.ho_ten, p.ma_ca, k.muc_thanh_thao, p.ngay
            FROM phan_cong p
            JOIN tram t ON t.ma_tram = p.ma_tram
            JOIN nhan_vien n ON n.ma_nv = p.ma_nv
            LEFT JOIN ky_nang k ON k.ma_nv = p.ma_nv AND k.ma_tram = p.ma_tram
            WHERE p.ma_lsx = ?
            ORDER BY t.thu_tu_tren_day_chuyen
        """, (chon_lsx,))
        st.dataframe(df_pc_cur, use_container_width=True, hide_index=True)

        if st.button("Phát lệnh sản xuất xuống trạm", type="primary"):
            try:
                P.release_order(chon_lsx)
                st.success(f"Đã phát lệnh **{chon_lsx}** xuống dây chuyền thành công!")
                st.rerun()
            except Exception as e:
                show_error(e)