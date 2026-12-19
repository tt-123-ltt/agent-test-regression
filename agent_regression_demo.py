# -*- coding: utf-8 -*-
"""
Agent 智能体接口回放回归脚本（作品集样例）
================================================

对应简历经历：
- 工具：Python + Requests
- 用途：对关键 Prompt 场景做版本回放比对，支撑回归基线
- 校验点：接口状态、返回结构、要点覆盖、RAG 引用依据与结论一致性

归因分层（与 Trace 链路交叉比对思路一致）：
- 接口缺陷：请求超时 / 限流 / 异常返回
- 检索缺陷：引用缺失、结论实体未在引用依据中出现（张冠李戴）
- 推理生成缺陷：要点漏覆盖、出现违禁表述、指代消解失败

演示说明：
- 下方 API_ENDPOINT 指向公开测试接口 httpbin.org（仅用于本地跑通演示，不对应任何公司内网环境）；
- 接入真实项目时，替换为真实网关地址、鉴权方式，并按真实响应字段调整 check_structure；
- 本脚本基于 Requests 直调与自写断言，未引入 pytest / CI 等框架，按实际使用情况描述。
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import requests

# ---- 配置（演示用公开测试接口；接入真实环境时替换）-------------------------
API_ENDPOINT = "https://httpbin.org/anything"
HEADERS = {"Content-Type": "application/json"}
TIMEOUT = 10
CASE_FILE = Path(__file__).with_name("test_cases.json")
REPORT_FILE = Path(__file__).with_name("regression_report_sample.json")


# ---- 接口调用 ---------------------------------------------------------------
def call_agent(prompt: str) -> Dict[str, Any]:
    """调用对话接口并归一化为统一响应结构。

    演示环境由 httpbin 回显请求内容；真实环境直接返回 answer / citations / trace_id。
    """
    payload = {"prompt": prompt, "scene": "test_regression"}
    resp = requests.post(API_ENDPOINT, headers=HEADERS, json=payload, timeout=TIMEOUT)
    resp.raise_for_status()
    raw = resp.json()
    echoed = raw.get("json", {})
    return {
        "answer": echoed.get("prompt", ""),
        "citations": echoed.get("citations", []),
        "trace_id": "demo-trace-0001",
    }


# ---- 断言与归因 -------------------------------------------------------------
class CaseResult:
    """单条用例回放结果，issues 按归因层分类记录。"""

    def __init__(self, case: Dict[str, Any]):
        self.case = case
        self.issues: List[str] = []

    @property
    def passed(self) -> bool:
        return len(self.issues) == 0

    def add(self, layer: str, message: str) -> None:
        self.issues.append(f"[{layer}] {message}")


def check_structure(result: CaseResult, body: Dict[str, Any]) -> None:
    """校验返回结构是否齐全。"""
    for field in ("answer", "trace_id"):
        if field not in body:
            result.add("接口缺陷", f"返回缺少字段: {field}")


def check_keyword_coverage(result: CaseResult, answer: str) -> None:
    """正向要点覆盖 + 逆向违禁表述检查。"""
    for kw in result.case.get("expected_keywords", []):
        if kw not in answer:
            result.add("推理缺陷", f"未覆盖要点: {kw}")
    for kw in result.case.get("forbidden_keywords", []):
        if kw in answer:
            result.add("生成缺陷", f"出现违禁表述: {kw}")


def check_citation_consistency(result: CaseResult, body: Dict[str, Any]) -> None:
    """RAG 场景：结论中的实体应能在引用依据中找到，防止张冠李戴。"""
    citations = body.get("citations", [])
    answer = body.get("answer", "")
    if not citations:
        result.add("检索缺陷", "回答未挂载引用依据")
        return
    cited_text = " ".join(c.get("content", "") for c in citations)
    for entity in re.findall(r"“([^”]+)”", answer):
        if entity not in cited_text:
            result.add("检索缺陷", f"结论实体“{entity}”未在引用依据中出现")


def run_case(case: Dict[str, Any]) -> CaseResult:
    result = CaseResult(case)
    try:
        body = call_agent(case["prompt"])
        check_structure(result, body)
        answer = body.get("answer", "")
        check_keyword_coverage(result, answer)
        if case.get("check_citation_consistency"):
            check_citation_consistency(result, body)
    except requests.Timeout:
        result.add("接口缺陷", "请求超时（对应工具调用超时 / 限流兜底场景）")
    except requests.RequestException as exc:
        result.add("接口缺陷", f"请求异常: {type(exc).__name__}")
    return result


# ---- 批量回放与报告输出 -----------------------------------------------------
def main() -> None:
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    results = [run_case(case) for case in cases]

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    report = {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": f"{passed / total * 100:.1f}%" if total else "0.0%",
        "details": [
            {
                "case_id": r.case["case_id"],
                "scenario": r.case["scenario"],
                "passed": r.passed,
                "issues": r.issues,
            }
            for r in results
        ],
    }

    REPORT_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"回放完成: {passed}/{total} 通过，通过率 {report['pass_rate']}")
    for r in results:
        flag = "PASS" if r.passed else "FAIL"
        print(f"{flag} {r.case['case_id']} {r.case['scenario']}")
        for issue in r.issues:
            print(f"    {issue}")


if __name__ == "__main__":
    main()
