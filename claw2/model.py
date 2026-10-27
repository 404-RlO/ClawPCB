"""Compatibility shim for DeepSeek thinking + tool message round trips."""
from langchain_deepseek import ChatDeepSeek


class ThinkingDeepSeek(ChatDeepSeek):
    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        # langchain-deepseek 1.1.1 parses reasoning_content, but the inherited
        # OpenAI serializer drops it. DeepSeek requires it back when tools exist.
        messages = self._convert_input(input_).to_messages()
        for source, target in zip(messages, payload["messages"], strict=True):
            if source.type == "ai":
                reasoning = source.additional_kwargs.get("reasoning_content")
                if isinstance(reasoning, str):
                    target["reasoning_content"] = reasoning
                elif source.usage_metadata and source.usage_metadata.get("output_token_details", {}).get("reasoning") == 0:
                    # DeepSeek may emit no reasoning delta for a zero-reasoning
                    # tool turn. Return the required field as an empty string.
                    target["reasoning_content"] = ""
                elif getattr(source, "tool_calls", None):
                    raise RuntimeError("DeepSeek工具消息缺少reasoning_content，已停止以避免错误回传")
        return payload
