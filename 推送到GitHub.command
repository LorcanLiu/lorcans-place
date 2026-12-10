#!/bin/bash
# 推送到 GitHub —— 双击运行，粘贴 token 即可（token 不会离开你的电脑）

export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin"
cd "/Users/lorcanliu/Documents/PyCode/单词记" || { echo "找不到项目目录"; read -n 1; exit 1; }

clear
echo "=============================================="
echo "   把代码推送到 GitHub"
echo "=============================================="
echo ""
echo "下一步：粘贴你新生成的 token（粘贴时屏幕不显示，是正常的），然后按回车。"
echo ""
printf "Token: "
read -r -s TOKEN
echo ""
echo ""

if [ -z "$TOKEN" ]; then
  echo "❌ 没有读到内容，已退出。"
  printf "按任意键关闭..."; read -n 1 -s -r; exit 1
fi

# 先查权限，避免白推
SCOPE=$(/usr/bin/curl -s -I -H "Authorization: token ${TOKEN}" https://api.github.com/user 2>/dev/null \
  | /usr/bin/grep -i "^x-oauth-scopes:" | /usr/bin/cut -d: -f2- | /usr/bin/tr -d ' \r')

echo "这个 token 的权限：[${SCOPE:-空}]"
if [ -z "$SCOPE" ] || ! echo "$SCOPE" | /usr/bin/grep -q "repo"; then
  echo ""
  echo "❌ 这个 token 没有 repo 权限，推不上去。"
  echo "   请重新生成，务必勾选 Select scopes 里的 repo。"
  echo "   生成地址：https://github.com/settings/tokens/new?scopes=repo&description=danciji"
  echo ""
  printf "按任意键关闭..."; read -n 1 -s -r; exit 1
fi

echo ""
echo "权限正常，开始推送……"
echo ""

REPO="https://${TOKEN}@github.com/LorcanLiu/lorcans-place.git"
if git push "$REPO" HEAD:main 2>&1 | tail -8; then
  echo ""
  echo "=============================================="
  echo "   ✅ 推送成功！"
  echo "=============================================="
  echo ""
  echo "接下来部署（只需三步）："
  echo "  1. 打开 https://share.streamlit.io 用 GitHub 登录"
  echo "  2. Create app → 选 LorcanLiu/lorcans-place"
  echo "  3. Branch 填 main，Main file path 填 vocab_app.py → Deploy"
  echo ""
  /usr/bin/open "https://share.streamlit.io"
else
  echo ""
  echo "❌ 推送失败，请把上面的错误信息截图发给 WorkBuddy。"
fi

echo ""
printf "按任意键关闭这个窗口..."; read -n 1 -s -r
