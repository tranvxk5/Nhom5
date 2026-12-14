from datetime import datetime
import plotly.express as px
import streamlit as st

from db.database import query_df
from services import equipment as E
from ui import require_role, show_error, sidebar


st.set_page_config(
    page_title="Thiết bị, OEE",
    layout="wide"
)

sidebar()
require_role("Tổ trưởng ca")

st.title("M6 - Thiết bị, dừng máy và OEE")
st.caption("Theo dõi tình trạng thiết bị, ghi nhận dừng máy và đánh giá hiệu suất sản xuất.")

# ==================================================
# 1. GHI NHẬN DỪNG MÁY
# ==================================================

st.subheader("1. Ghi nhận dừng máy")

with st.expander("Mở biểu mẫu ghi nhận dừng máy", expanded=True):

    thiet_bi = query_df(
        "SELECT ma_tb FROM thiet_bi ORDER BY ma_tb"
    )

    nguyen_nhan = query_df(
        "SELECT ma_nguyen_nhan FROM nguyen_nhan_dung ORDER BY ma_nguyen_nhan"
    )

    if thiet_bi.empty:
        st.warning("Chưa có dữ liệu thiết bị.")
    elif nguyen_nhan.empty:
        st.warning("Chưa có dữ liệu nguyên nhân dừng máy.")
    else:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with st.form("form_ghi_dung_may"):

            c1, c2 = st.columns(2)

            tb = c1.selectbox(
                "Thiết bị",
                options=thiet_bi["ma_tb"].tolist()
            )

            nn = c2.selectbox(
                "Nguyên nhân dừng",
                options=nguyen_nhan["ma_nguyen_nhan"].tolist()
            )

            c3, c4 = st.columns(2)

            bat_dau = c3.text_input(
                "Thời điểm bắt đầu",
                value=now_str
            )

            ket_thuc = c4.text_input(
                "Thời điểm kết thúc",
                value=now_str
            )

            st.caption(
                "Định dạng thời gian: YYYY-MM-DD HH:MM:SS"
            )

            submit = st.form_submit_button(
                "Ghi nhận dừng máy",
                type="primary",
                use_container_width=True
            )

            if submit:
                if not bat_dau.strip() or not ket_thuc.strip():
                    st.error("Vui lòng nhập đầy đủ thời gian.")
                else:
                    try:
                        start_dt = datetime.strptime(bat_dau.strip(), "%Y-%m-%d %H:%M:%S")
                        end_dt = datetime.strptime(ket_thuc.strip(), "%Y-%m-%d %H:%M:%S")

                        if end_dt < start_dt:
                            st.error("Thời điểm kết thúc phải lớn hơn hoặc bằng thời điểm bắt đầu.")
                        else:
                            E.record_downtime(
                                tb,
                                bat_dau.strip(),
                                ket_thuc.strip(),
                                nn
                            )
                            st.success("Đã ghi nhận dừng máy thành công.")
                            st.rerun()
                    except ValueError:
                        st.error("Sai định dạng thời gian. Vui lòng nhập theo dạng YYYY-MM-DD HH:MM:SS.")
                    except Exception as exc:
                        show_error(exc)


st.divider()

# ==================================================
# 2. OEE THEO TRẠM
# ==================================================

st.subheader("2. Hiệu suất thiết bị OEE theo trạm")

tu, den = E.production_window()

if tu is None or den is None:
    st.info("Chưa có dữ liệu sản xuất để tính OEE.")
else:
    c1, c2 = st.columns(2)

    tu = c1.text_input(
        "Thời gian bắt đầu",
        value=str(tu),
        key="oee_tu"
    )

    den = c2.text_input(
        "Thời gian kết thúc",
        value=str(den),
        key="oee_den"
    )

    if st.button("Cập nhật OEE", type="primary"):
        st.rerun()

    try:
        oee = E.oee_all(tu, den)

        if oee.empty:
            st.warning("Không có dữ liệu OEE trong khoảng thời gian này.")
        else:
            # Biểu đồ OEE theo trạm
            st.markdown("**Biểu đồ các chỉ số A, P, Q và OEE**")

            chi_so = [
                cot for cot in ["A", "P", "Q", "OEE"]
                if cot in oee.columns
            ]

            if chi_so:
                fig = px.bar(
                    oee,
                    x="ma_tram",
                    y=chi_so,
                    barmode="group",
                    labels={
                        "ma_tram": "Trạm sản xuất",
                        "value": "Tỷ lệ",
                        "variable": "Chỉ số"
                    },
                    title="Hiệu suất thiết bị theo từng trạm"
                )

                fig.update_layout(
                    yaxis_title="Tỷ lệ",
                    xaxis_title="Trạm",
                    yaxis_tickformat=".0%",
                    legend_title="Chỉ số"
                )

                st.plotly_chart(
                    fig,
                    use_container_width=True
                )

            st.markdown("**Bảng chi tiết OEE theo trạm**")

            st.dataframe(
                oee,
                use_container_width=True,
                hide_index=True
            )

    except Exception as e:
        st.error(f"Không thể tính OEE: {e}")


st.divider()

# ==================================================
# 3. THỐNG KÊ THỜI GIAN DỪNG MÁY
# ==================================================

st.subheader("3. Thống kê thời gian dừng máy")

try:
    downtime = E.downtime_summary()

    if downtime.empty:
        st.info("Chưa có dữ liệu dừng máy.")
    else:
        st.dataframe(
            downtime,
            use_container_width=True,
            hide_index=True
        )

except Exception as e:
    st.error(f"Không thể tải thống kê dừng máy: {e}")


st.divider()

st.caption(
    "MES CD03 - Quản lý thiết bị và hiệu suất sản xuất"
)