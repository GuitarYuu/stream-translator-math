# -*- coding: utf-8 -*-
"""数学特化层：确定性误听修正（规则库来自 25 讲人工校对的约 2000 处修订）。

用法：main.py 在 transcriber 与 translator 之间插入 MathRuleCorrector（--math_no_rules 关闭）。
规则库与术语表在 math_assets/，随每场讲座校对增量扩充。
"""
import json
import os
import re

from .common import LoopWorkerBase, INFO

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "math_assets")


def load_rules():
    path = os.path.join(ASSETS, "known_confusions.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)["rules"]


def series_prompt(series: str) -> str:
    """IWoAT 系列定制 ASR 热词提示词（chromatic / infcat）。"""
    path = os.path.join(ASSETS, "prompts", f"{series}_asr.txt")
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


class MathRuleCorrector(LoopWorkerBase):
    """确定性误听修正：对每个识别段落的文本应用规则库（106 条，精确匹配）。"""

    def __init__(self, rules=None, print_result: bool = True):
        self.rules = rules if rules is not None else load_rules()
        self.print_result = print_result

    def correct(self, text: str):
        applied = []
        for bad, good in self.rules:
            pattern = re.compile(re.escape(bad), re.IGNORECASE)
            if pattern.search(text):
                text = pattern.sub(good, text)
                applied.append((bad, good))
        return text, applied

    def loop(self, input_queue, output_queue):
        while True:
            task = input_queue.get()
            if task.transcript:
                fixed, applied = self.correct(task.transcript)
                if applied and self.print_result:
                    fixes = ", ".join(f"{b}→{g}" for b, g in applied[:5])
                    more = f" (+{len(applied)-5})" if len(applied) > 5 else ""
                    print(f'{INFO}[数学纠错] {fixes}{more}')
                task.transcript = fixed
            output_queue.put(task)
