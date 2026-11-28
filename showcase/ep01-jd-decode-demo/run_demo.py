"""Run the EP01 skill on a synthetic JD using explicitly configured environment variables."""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

import jd_decode
from skill_executor import SkillExecutor
from test_jd_decode import JD


def main():
    config = os.environ.copy()
    provider_keys = {
        "bailian": ("DASHSCOPE_API_KEY", "BAILIAN_MODEL"),
        "deepseek": ("DEEPSEEK_API_KEY", "DEEPSEEK_MODEL"),
        "openai": ("OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL"),
    }
    provider = next((p for p, keys in provider_keys.items() if config.get(keys[0])), None)
    if provider is None:
        raise RuntimeError("Set DASHSCOPE_API_KEY, DEEPSEEK_API_KEY or OPENAI_API_KEY in the environment first")
    for key in provider_keys[provider]:
        if config.get(key):
            os.environ[key] = config[key]
        else:
            os.environ.pop(key, None)

    executor = SkillExecutor(provider)
    print("Generating with shared runtime model:", provider, executor.model, flush=True)
    (OUT / "input-jd.txt").write_text(JD + "\n", encoding="utf-8")
    calls = []

    def call_json(messages):
        start = time.monotonic()
        name = executor.model.lower()
        extra = None
        if name.startswith("kimi"):
            extra = {"thinking": {"type": "disabled"}, "temperature": 0.6}
        elif name.startswith(("deepseek", "glm")):
            extra = {"thinking": {"type": "disabled"}}
        elif name.startswith("qwen") or provider == "bailian":
            extra = {"enable_thinking": False}
        response = executor.client.chat.completions.create(
            model=executor.model,
            messages=messages,
            temperature=0,
            max_tokens=6000,
            response_format={"type": "json_object"},
            extra_body=extra,
        )
        content = response.choices[0].message.content or ""
        (OUT / f"model-response-{len(calls) + 1}.json").write_text(content, encoding="utf-8")
        calls.append({
            "seconds": round(time.monotonic() - start, 2),
            "finish_reason": response.choices[0].finish_reason,
            "usage": response.usage.model_dump() if response.usage else None,
        })
        print("Model response received:", calls[-1], flush=True)
        return content

    status = {
        "time": datetime.now().astimezone().isoformat(),
        "skill": "jd-decode",
        "input_source": "backend/test_jd_decode.py::JD (synthetic fixture)",
        "provider": provider,
        "model": executor.model,
        "calls": calls,
    }
    try:
        result = jd_decode.run(JD, call_json)
    except Exception as exc:
        status.update(status="failed", error_type=type(exc).__name__, http_status=getattr(exc, "status_code", None))
        (OUT / "run-status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        causes = []
        current = exc
        while current is not None:
            causes.append(type(current).__name__)
            current = current.__cause__
        print("RUN_FAILED:", " -> ".join(causes), "HTTP", status["http_status"], flush=True)
        return 1

    report = result["report"]
    (OUT / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    intro = (
        "# EP01 试用：增长数据分析岗位示例\n\n"
        "输入采用仓库测试用的虚构 JD，不代表某家公司的真实招聘要求。"
        "本结果由模型即时生成，再经过 Skill 的结构与原文引用检查。\n\n"
    )
    (OUT / "result.md").write_text(intro + result["markdown"] + "\n", encoding="utf-8")
    status.update(status="passed", validation_errors=jd_decode.validate(report, jd_decode.split_jd_items(JD)))
    (OUT / "run-status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("OUTPUT:", OUT / "result.md")
    print(result["markdown"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
