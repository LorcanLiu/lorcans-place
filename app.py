"""
最简单的 Streamlit 网页 —— Hello World 级别
只做一件事：在网页上打招呼。适合作为你的第一个入门页面。
"""

import streamlit as st

st.title("👋 Hello World")

# 一个小输入框：输入名字，下面实时显示问候语
name = st.text_input("请输入你的名字", "世界")
st.write(f"你好，{name}！欢迎来到我的第一个 Streamlit 网页 🎉")

# 一个小按钮：点一下显示一条消息
if st.button("点我试试"):
    st.balloons()
    st.success("🎈 页面跑通啦！")
