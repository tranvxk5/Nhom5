import streamlit as st


def sidebar():
    st.sidebar.title("MES - Quản lý sản xuất")
    st.sidebar.markdown("---")
    st.sidebar.subheader("Thông tin người dùng")

    role = st.sidebar.selectbox(
        "Chọn vai trò",
        [
            "Quản trị hệ thống",
            "Kế hoạch viên",
            "Tổ trưởng ca",
            "Công nhân vận hành",
            "Nhân viên QC",
            "Quản đốc"
        ]
    )
    st.session_state["role"] = role

    st.sidebar.markdown("---")
    st.sidebar.caption("Hệ thống MES giả định – CD05")
    st.sidebar.caption("Học phần ME6182")


def require_role(*allowed_roles):
    """Kiểm tra vai trò hiện tại; nếu không thuộc danh sách cho phép thì dừng trang."""
    current_role = st.session_state.get("role", "Quản trị hệ thống")
    if allowed_roles and current_role not in allowed_roles and current_role != "Quản trị hệ thống":
        st.warning(
            f"Vai trò hiện tại (**{current_role}**) không có quyền thao tác trang này. "
            f"Vui lòng chọn một trong các vai trò: {', '.join(allowed_roles)} ở thanh bên."
        )
        st.stop()


def show_error(err):
    """Hiển thị thông báo lỗi thân thiện trên giao diện."""
    if isinstance(err, NotImplementedError):
        st.info(f"Chức năng đang chờ hoàn thiện: {err}")
    else:
        st.error(f"Lỗi thực thi: {err}")