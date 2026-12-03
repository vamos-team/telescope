"""ANALYSIS(검토) 파이프라인: 캔버스의 주장이 근거로 뒷받침되는지 점검한다.

설계: docs/ai/analysis-agent.md. 지침: analysis/prompts/*.md.
LLM과 자료(retrieval)는 함수로 주입받는다. 이 패키지는 DuckDB·ChromaDB를 열지 않는다.
"""

from analysis.graph import make_analysis_pipeline

__all__ = ["make_analysis_pipeline"]
