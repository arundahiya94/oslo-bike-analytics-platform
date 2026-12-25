import streamlit as st

import auth

_, middle, _ = st.columns([1, 2, 1])
with middle:
    with st.form("login"):
        username = st.text_input("User name")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        role = auth.verify(username.strip(), password)
        if role:
            st.session_state["role"] = role
            st.rerun()
        st.error("Wrong user name or password.")
    st.caption(auth.demo_hint())
    st.caption("A prototype login, not real security. All data shown is public.")
