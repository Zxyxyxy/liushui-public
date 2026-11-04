"""首页输入框：一句话属于哪个场景（求职 / 留学 / 考试 / 提效）。

前端先用关键词判断，命中了就不来这里；关键词没命中的句子（比如「投字节产品岗」）才调一次模型。
只让模型回一个场景 id，几十个 token；判断不了、超时、出错一律返回 None，前端让用户自己选。
发给模型前先脱敏（手机号、邮箱、证件号、卡号）。
"""

import json
import re
from typing import Any, Dict, Optional

from pii import mask_pii

SCENES = ("job", "abroad", "exam", "study")

PROMPT = """你是一个分类器。判断大学生说的这句话，属于下面哪个场景，只回一个 JSON：{"scene": "<id>"}。

- job：求职、实习、校招秋招、投递公司岗位、简历、笔试面试、offer
- abroad：出国留学或境外读研、选校、申请材料（PS、CV、推荐信）、语言考试（雅思托福 GRE）、录取
- exam：学校里的考试复习，期末、考研、四六级、刷题、错题、模拟卷
- study：课程作业和日常学习任务，PPT、汇报、论文、报告、笔记、润色、翻译
- none：和上面都无关，或者实在看不出来

只回 JSON，不要解释。"""

# 关了思维链实测 3–5 秒；留出余量，但不能让用户在首页干等太久
TIMEOUT = 12.0


def classify(client: Any, model: str, text: str, extra_body: Optional[Dict[str, Any]] = None) -> Optional[str]:
    text = (text or "").strip()[:500]
    if not text or client is None:
        return None
    masked, _ = mask_pii(text)
    try:
        resp = client.with_options(timeout=TIMEOUT, max_retries=0).chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": masked}],
            temperature=0,
            max_tokens=20,
            extra_body=extra_body,
        )
        raw = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        print(f"⚠️  场景识别失败：{type(e).__name__}: {e}")
        return None
    return parse(raw)


def parse(raw: str) -> Optional[str]:
    """从模型回复里取场景 id。模型偶尔会包一层代码块或多说两句，宽松地找。"""
    m = re.search(r"\{.*?\}", raw, re.S)
    if m:
        try:
            v = str(json.loads(m.group(0)).get("scene") or "").strip().lower()
            return v if v in SCENES else None
        except Exception:
            pass
    v = raw.strip().strip('"').lower()
    return v if v in SCENES else None
