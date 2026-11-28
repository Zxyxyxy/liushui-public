# 流水 Skill 系列内容与演示

这里保存 EP01 / EP02 / EP04 可继续编辑的内容、HTML 生成器和展示图。HTML 是离线阅读与流程回放，不提供实时模型对话。

| 内容 | 入口 | 可维护源码 |
| --- | --- | --- |
| EP01 · JD 拆解 | [六图源页面](ep01-xiaohongshu-images/源文件.html)、[结果正文](ep01-jd-decode-demo/result.md) | HTML、JD 样例与历史模型输出 |
| EP02 · 面试准备 | [阅读报告](ep02-interview-prep/面试预判与追问.html) | [正文](ep02-interview-prep/面试准备-原文.md)、类别常见题、build_html.py |
| EP04 · 模拟面试 | [当前八图预览](ep04-mock-interview/v2-完整面试流程/效果图预览.html)、[三阶段报告](ep04-mock-interview/v2-完整面试流程/模拟面试-三阶段演示.html) | 完整对话、生成器、CSS、批注 JSON |
| EP04 · 早期长版 | [阅读报告](ep04-mock-interview/模拟面试-自问自答演示.html)、[六图预览](ep04-mock-interview/效果图预览.html) | 初版对话与生成器 |

下载或克隆仓库后，在浏览器打开 HTML；GitHub 文件页仅展示源码。

## 发布范围与素材边界

EP01 测试运行使用虚构 JD；TikTok 岗位拆解是另一份演示资料，不表示岗位仍在招聘。EP02 / EP04 基于已有材料与 AI 演示改编，公开稿移除了真实简历、身份与公司项目专名，并将成果数值替换为演示值。不要用公开稿恢复个人履历，也不要把对话当作真人面试记录。

保留可编辑源文件及当前展示产物；重复 ZIP、重复导出文件夹、历史截图、原始简历、私人交接记录和本机验收日志没有收录。原始本地文件未改动。通用 Skill 维护在 [zzzzxy-skills](https://github.com/Zxyxyxy/zzzzxy-skills)，此目录只是系列内容展示。

## 重建

从仓库根目录执行，均不调用模型：

```bash
python3 showcase/ep02-interview-prep/build_html.py
python3 showcase/ep04-mock-interview/build_demo.py
python3 showcase/ep04-mock-interview/v2-完整面试流程/build_report.py
```

效果图生成器会内嵌报告截图；修改报告后，应先从对应 HTML 重新截图，再运行两个目录各自的 `build_effects.py`。v2 报告概览截图为 1060×1068；八张展示图为 1200×1600。批注依赖原句和截图位置，改文案后需一同复核。

EP01 的 `run_demo.py` 是真实模型调用入口，需要先安装后端依赖并在当前终端设置自己的模型环境变量；它会覆盖所在目录的历史结果。查看既有输出不需要运行此脚本。
