import streamlit as st

from db import database as db
from services import master_data as M
from ui import require_role, show_error

st.set_page_config(page_title="Dữ liệu nền", layout="wide")
require_role("Quản trị hệ thống")
st.title("M1 Dữ liệu nền")

table = st.selectbox("Bảng dữ liệu", db.MASTER_TABLES)
df = db.list_rows(table)
st.dataframe(df, width="stretch", hide_index=True)

with st.expander("Thêm một dòng"):
    with st.form("them"):
        values = {c: st.text_input(c, key=f"add_{table}_{c}") for c in df.columns}
        if st.form_submit_button("Lưu"):
            data = {k: (v if v != "" else None) for k, v in values.items()}
            if show_error(db.insert_row, table, data) is not None:
                st.success("Đã thêm")
                st.rerun()

with st.expander("Sửa một dòng"):
    if df.empty:
        st.info("Bảng dữ liệu đang trống, chưa có dòng nào để sửa.")
    else:
        key_col_edit = df.columns[0]
        keys_edit = df[key_col_edit].astype(str).tolist()
        selected_key = st.selectbox(f"Chọn {key_col_edit} cần sửa", keys_edit, key=f"sel_edit_{table}")

        row_data = df[df[key_col_edit].astype(str) == selected_key].iloc[0]
        with st.form(f"sua_{table}_{selected_key}"):
            edit_values = {}
            for c in df.columns:
                cur_val = "" if row_data[c] is None else str(row_data[c])
                # Khóa chính để disabled để tránh lỗi ràng buộc khóa ngoại khi cập nhật
                is_pk = (c == key_col_edit)
                edit_values[c] = st.text_input(
                    c,
                    value=cur_val,
                    disabled=is_pk,
                    key=f"edit_{table}_{selected_key}_{c}",
                )

            if st.form_submit_button("Cập nhật"):
                update_data = {
                    k: (v if v != "" else None)
                    for k, v in edit_values.items()
                    if k != key_col_edit
                }
                if not update_data:
                    st.warning("Bảng này chỉ có một cột khóa chính, không có trường dữ liệu khác để sửa.")
                else:
                    try:
                        db.update_row(table, key_col_edit, selected_key, update_data)
                        st.success(f"Đã cập nhật dòng {key_col_edit} = {selected_key}")
                        st.rerun()
                    except Exception as e:
                        show_error(e)

with st.expander("Xóa một dòng"):
    key_col = df.columns[0]
    key = st.selectbox(f"Chọn {key_col}", df[key_col].astype(str).tolist() if not df.empty else [], key=f"sel_del_{table}")
    if st.button("Xóa") and key:
        show_error(db.delete_row, table, key_col, key)
        st.rerun()

st.subheader("Kiểm tra dữ liệu nền")
# TODO Buổi 2: viết M.validate_master_data và M.get_stock trong services/master_data.py
try:
    issues = M.validate_master_data()
except NotImplementedError:
    st.info("Chưa viết validate_master_data (Buổi 2)")
    st.stop()
if issues.empty:
    st.success("Không phát hiện vấn đề")
else:
    st.dataframe(issues, width="stretch", hide_index=True)
st.subheader("Tồn kho vật tư")
st.dataframe(M.get_stock(), width="stretch", hide_index=True)