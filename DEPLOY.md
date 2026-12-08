# 部署成网址

网页版是 `app.py`（Streamlit）。部署后得到一个公开网址，可写进论文供读者使用。使用者的 API Key 只保存在各自的浏览器会话中，服务器不保存。

## 方式一：Streamlit Community Cloud（免费）

1. 在 GitHub 新建一个公开仓库，把本文件夹的全部内容上传（`app.py`、`harness.py`、`llm.py`、`rules.py`、`config.toml`、`prompts/`、`projects/`、`replay/`、`requirements.txt` 等）。
2. 用 GitHub 账号登录 https://share.streamlit.io ，点 “Create app”，选这个仓库、分支 main、主文件 `app.py`。
3. 在 “Advanced settings” 里把 Python 版本设为 3.11 或更高（程序用到 tomllib）。
4. “App URL” 可以自定一个子域名，例如 `bnu-mat`，网址即为 `https://bnu-mat.streamlit.app`。点 Deploy，几分钟后即可访问。

国内部分网络访问 streamlit.app 不稳定。面向国内读者时，可以把同一套文件部署到支持 Streamlit 的国内平台或学校服务器上。

## 方式二：学校或自己的服务器

```bash
pip install -r requirements.txt
streamlit run app.py --server.port 8501 --server.address 0.0.0.0
```

再由网络管理员配置域名和 HTTPS 即可。

## 部署后自查

- 打开网址，侧栏选“演示一：纪录片解说词”，点“载入演示项目”，再到第二页运行，应得到 7 条待裁决段落；选“演示二：学院网站英文版”应得到 174 条。
- 选“我的项目”，粘贴几行原文，填入一个 DeepSeek Key，把各角色都临时设成 deepseek，跑通一次。
