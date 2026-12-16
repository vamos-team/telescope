"""VLM 처리기 구현. parsers가 정한 인터페이스(parsers.vision.VisionHandler)를 따른다.

parsers는 네트워크에 접근하지 않으므로, 외부 API를 부르는 처리기는 이 패키지에 둔다.
공급자(OpenAI·Claude)는 `LLM_PROVIDER`로 고른다(vision.llm, #983).
"""
from .openai_handler import (DEFAULT_MODEL, OpenAIVisionHandler, Usage, VisionFormatError,
                             from_env)

__all__ = ["DEFAULT_MODEL", "OpenAIVisionHandler", "Usage", "VisionFormatError", "from_env"]
# Claude 처리기는 vision.claude_handler.ClaudeVisionHandler. anthropic 패키지를 쓸 때만 불러오도록 여기서 꺼내지 않는다
