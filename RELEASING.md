# 发布流程

1. 核查许可、隐私、源码与历史，运行全部模拟测试，更新CHANGELOG与真实截图。
2. 公共源码必须来自已审查的公开分支，不将私人开发分支或本地归档标签推送到远程。
3. 本地私人历史保持原样；首次公开分支可采用独立的干净根提交，后续公开版本继承公开分支提交，不强制推送。
4. 使用公开源码重建Windows-x64包，附第三方许可及SHA256SUMS；不要把dist提交到源码Git。
5. 仓库可见性和许可证须所有者确认后，才创建仓库、推送、打tag或创建Release。
6. 等待Actions真实通过，核查README图片、Release资产及校验和；没有云端结果时不得宣称成功。

开发依赖为Python3.12 + requirements.txt。可用干净目录执行 `python -m venv .venv`、安装依赖、运行测试、执行build.bat验证可复现流程。

## 本项目的分支约定

本地私人开发分支为 `main`；可公开分支为 `public/main`。前者保留本地历史，后者从经隐私审查的独立根提交开始。远程GitHub默认分支名为 `main`。

后续修改先在本地建立回退提交、运行测试，再把审查过的变更移至以 `public/main` 为父历史的发布工作区提交。禁止将私人分支合并或rebase到公开分支，以免泄露旧历史。

已设置远程安全推送规则时，使用以下显式命令更新源码：

```powershell
git push origin public/main:refs/heads/main
```

发布标签必须指向公开分支提交，单独推送该标签；不要使用 `--all`、`--mirror`、`--tags` 或强制推送。每次检查Actions真实结果，更新CHANGELOG并重建EXE和SHA256。首次发布不推送本地baseline标签。
