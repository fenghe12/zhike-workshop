from __future__ import annotations

import base64
import ast
import json
import logging
import mimetypes
import random
import re
import time
import uuid
import io
import os
import shutil
import subprocess
import tempfile
from http.client import HTTPException
from pathlib import Path
from typing import Any, Iterable
from urllib import error, request

from .config import Settings


COMPACT_JSON_GBNF = r'''
root ::= value
value ::= object | array | string | number | "true" | "false" | "null"
object ::= "{" (string ":" value ("," string ":" value)*)? "}"
array ::= "[" (value ("," value)*)? "]"
string ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\""
number ::= "-"? ("0" | [1-9] [0-9]*) ("." [0-9]+)? ([eE] [+-]? [0-9]+)?
'''


class GatewayError(RuntimeError):
    pass


class GatewayJSONError(GatewayError):
    def __init__(self, message: str, *, raw_text: str = "", attempts: int = 1):
        super().__init__(message)
        self.raw_text = raw_text
        self.attempts = attempts


def _save_response_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)


def _curl_json(url, encoded, headers, timeout):
    """Use system TLS transport without placing credentials in command arguments."""
    with tempfile.TemporaryDirectory(prefix="smartcourse-request-") as temporary:
        root = Path(temporary)
        body, response = root / "request.json", root / "response.json"
        body.write_bytes(encoded)
        configuration = "url = " + json.dumps(url) + "\n"
        configuration += "\n".join("header = " + json.dumps(f"{key}: {value}") for key, value in headers.items())
        result = subprocess.run([shutil.which("curl"), "--config", "-", "--silent", "--show-error",
                                 "--connect-timeout", "20", "--max-time", str(timeout),
                                 "--data-binary", "@" + str(body), "--output", str(response),
                                 "--write-out", "%{http_code}"], input=configuration, text=True,
                                capture_output=True, timeout=timeout + 5)
        if result.returncode:
            raise GatewayError(f"HTTPS 传输失败，返回码 {result.returncode}")
        raw = response.read_bytes()
        status = int(result.stdout)
        if status >= 400:
            raise error.HTTPError(url, status, "API request failed", {}, io.BytesIO(raw))
        return json.loads(raw.decode("utf-8"))


def _embedded_kimi_key() -> str:
    """Credentials are supplied exclusively through runtime configuration."""
    return ""


def _file_as_data_url(path: Path) -> str:
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _extract_text(payload: dict[str, Any]) -> str:
    texts: list[str] = []
    for item in payload.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict):
                continue
            value = content.get("text")
            if isinstance(value, str) and value.strip():
                texts.append(value.strip())
    if texts:
        return "\n".join(texts)

    for choice in payload.get("choices", []):
        if not isinstance(choice, dict):
            continue
        value = choice.get("text")
        if not value and isinstance(choice.get("message"), dict):
            value = choice["message"].get("content")
        if isinstance(value, str) and value.strip():
            texts.append(value.strip())
    if texts:
        return "\n".join(texts)
    raise GatewayError("网关返回中没有可解析的文本内容")


def extract_json(text: str) -> Any:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    starts = [(cleaned.find("{"), "{", "}"), (cleaned.find("["), "[", "]")]
    starts = [item for item in starts if item[0] >= 0]
    if not starts:
        raise GatewayJSONError("网关文本中没有 JSON 对象", raw_text=text)
    start, opening, closing = min(starts, key=lambda item: item[0])
    depth = 0
    quoted = False
    escaped = False
    for index in range(start, len(cleaned)):
        char = cleaned[index]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(cleaned[start : index + 1])
                except ValueError as exc:
                    raise GatewayJSONError("网关返回的 JSON 格式无效", raw_text=text) from exc
    raise GatewayJSONError("网关返回的 JSON 不完整", raw_text=text)


class ResponsesGateway:
    def __init__(self, settings: Settings | None = None, timeout: int = 180):
        self.settings = settings or Settings.from_env()
        self.timeout = int(os.environ.get('SMARTCOURSE_GATEWAY_TIMEOUT', timeout))

    def respond(
        self,
        text: str,
        *,
        image_paths: Iterable[Path] = (),
        image_urls: Iterable[str] = (),
        reasoning_effort: str = "medium",
        max_output_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
        context_prefix_characters: int | None = None,
        context_images_in_prefix: bool = True,
        retries: int = 4,
        response_record_path: Path | None = None,
        sampling_profile: str | None = None,
    ) -> str:
        from .teaching_memory import apply_current_memory
        text = apply_current_memory(text)
        if self.settings.gateway_model in {'codex-host-agent','codex-independent-supervisor'}:
            token=self.settings.gateway_token
            if not token:raise GatewayError('当前Codex本地传输验证字段未显式配置；不读取其他模型凭据。')
        else:
            token = self.settings.gateway_token or _embedded_kimi_key()
        if not token:
            raise GatewayError("缺少 KIMI_API_KEY 环境变量")

        split_context=False
        if "api.kimi.com" in self.settings.gateway_url or self.settings.gateway_url.rstrip("/").endswith("chat/completions"):
            image_paths = tuple(image_paths or ())
            image_urls = tuple(image_urls or ())
            if (image_paths or image_urls) and "api.kimi.com" in self.settings.gateway_url:
                raise GatewayError("当前 Kimi 文本接口不接收图片输入")
            from urllib.parse import urlparse
            split_context=(context_prefix_characters is not None
                and os.environ.get('SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL')==self.settings.gateway_url
                and urlparse(self.settings.gateway_url).hostname in {'localhost','127.0.0.1','::1'}
                and self.settings.gateway_model.startswith('Qwen3.6'))
            if split_context and (isinstance(context_prefix_characters,bool)
                    or not isinstance(context_prefix_characters,int)
                    or not 0<context_prefix_characters<len(text)):
                raise GatewayError('模型上下文与修订反馈的关联位置无效。')
            context_text=text[:context_prefix_characters]if split_context else text
            message_content: Any = context_text
            images=[]
            if image_paths or image_urls:
                images.extend({"type": "image_url", "image_url": {"url": _file_as_data_url(path)}} for path in image_paths)
                images.extend({"type": "image_url", "image_url": {"url": url}} for url in image_urls)
                if not split_context or context_images_in_prefix:
                    message_content=[{"type":"text","text":context_text},*images]
            body: dict[str, Any] = {
                "model": self.settings.gateway_model,
                "messages": [{"role": "user", "content": message_content}],
                "stream": False,
                "temperature": float(os.environ.get('SMARTCOURSE_GATEWAY_TEMPERATURE', '1')),
                # Kimi K3 may use part of the completion budget for reasoning.
                # Keep enough room for the final content even for short checks.
                "max_tokens": max(512, max_output_tokens or 8192),
            }
            if split_context:
                remainder=text[context_prefix_characters:]
                specific=([{'type':'text','text':remainder},*images]
                    if images and not context_images_in_prefix else remainder)
                body['messages'].append({'role':'user','content':specific})
                body['cache_prompt']=True
            from urllib.parse import urlparse
            if (os.environ.get('SMARTCOURSE_QWEN_SAMPLING_PROFILE')=='official-nonthinking'
                    and urlparse(self.settings.gateway_url).hostname in {'localhost','127.0.0.1','::1'}
                    and self.settings.gateway_model.startswith('Qwen3.6')):
                body.update(temperature=.7,top_p=.8,top_k=20,min_p=0.,presence_penalty=1.5,repeat_penalty=1.,
                    chat_template_kwargs={'enable_thinking':False})
            if (sampling_profile=='grounded-vision-review'
                    and urlparse(self.settings.gateway_url).hostname in {'localhost','127.0.0.1','::1'}
                    and self.settings.gateway_model.startswith('Qwen3.6')):
                body.update(temperature=.1,top_p=.9,top_k=20,min_p=0.,presence_penalty=0.,repeat_penalty=1.,
                    chat_template_kwargs={'enable_thinking':False})
            if response_schema is not None:
                compact=(response_schema=={}
                    and os.environ.get('SMARTCOURSE_LLAMA_COMPACT_JSON_URL')==self.settings.gateway_url
                    and urlparse(self.settings.gateway_url).hostname in {'localhost','127.0.0.1','::1'}
                    and self.settings.gateway_model.startswith('Qwen3.6'))
                if compact:body['grammar']=COMPACT_JSON_GBNF
                else:body["response_format"] = {"type": "json_object", "schema": response_schema}
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            }
        else:
            content: list[dict[str, str]] = [{"type": "input_text", "text": text}]
            for path in image_paths:
                content.append({"type": "input_image", "image_url": _file_as_data_url(path)})
            for url in image_urls:
                content.append({"type": "input_image", "image_url": url})

            body = {
                "model": self.settings.gateway_model,
                "input": [{"role": "user", "content": content}],
                "stream": False,
                "reasoning": {"effort": reasoning_effort, "summary": "detailed"},
            }
            if max_output_tokens:
                body["max_output_tokens"] = max_output_tokens

            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "BCS-APIHub-RequestId": str(uuid.uuid4()),
                "X-CHJ-GWToken": token,
            }

        last_error: Exception | None = None
        for attempt in range(retries):
            try:
                if "api.kimi.com" in self.settings.gateway_url and shutil.which("curl"):
                    payload = _curl_json(self.settings.gateway_url, encoded, headers, self.timeout)
                else:
                    req = request.Request(self.settings.gateway_url, data=encoded, headers=headers, method="POST")
                    with request.urlopen(req, timeout=self.timeout) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                raw_text = _extract_text(payload)
                if response_record_path is not None:
                    _save_response_record(Path(response_record_path), {
                        "rawText": raw_text,
                        "model": payload.get("model", self.settings.gateway_model),
                        "generationProvenance":payload.get("generation_provenance"),
                        "finishReasons": [choice.get("finish_reason") for choice in payload.get("choices", [])
                                          if isinstance(choice, dict)],
                        "status": payload.get("status"),
                        "incompleteDetails": payload.get("incomplete_details"),
                        "usage": payload.get("usage"),
                        "modelParameters":{key:body[key] for key in ('temperature','top_p','top_k','min_p','presence_penalty','repeat_penalty','chat_template_kwargs') if key in body},
                        "jsonOutputLayout":"compact_generic_json"if body.get('grammar')==COMPACT_JSON_GBNF else "provider_default",
                        "inputMessageLayout":("shared_context_then_visual_request"if split_context and images and not context_images_in_prefix
                            else "shared_context_then_repair"if split_context else "single_user_message"),
                    })
                return raw_text
            except error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                last_error = GatewayError(f"网关 HTTP {exc.code}: {detail}")
                if exc.code not in {408, 429, 500, 502, 503, 504}:
                    break
            except (error.URLError, HTTPException, TimeoutError, subprocess.TimeoutExpired, json.JSONDecodeError, GatewayError) as exc:
                last_error = exc
            if attempt + 1 < retries:
                time.sleep(min(2**attempt, 12) + random.random())
        raise GatewayError(f"网关请求失败：{last_error}")

    def respond_json(self, text: str, *, json_retries: int = 3,
                     json_record_dir: Path | None = None, **kwargs: Any) -> Any:
        if isinstance(json_retries, bool) or not isinstance(json_retries, int) or not 0 <= json_retries <= 3:
            raise ValueError("JSON 重试次数必须为 0 至 3")
        prompt = text
        for attempt in range(json_retries + 1):
            record_path = Path(json_record_dir) / f"attempt-{attempt + 1}.json" if json_record_dir is not None else None
            options = dict(kwargs)
            from urllib.parse import urlparse
            if ('response_schema' not in options and urlparse(self.settings.gateway_url).hostname
                    in {'127.0.0.1','localhost','::1'}
                    and self.settings.gateway_url.rstrip('/').endswith('/chat/completions')):
                options['response_schema'] = {}
            if record_path is not None:
                options["response_record_path"] = record_path
            raw = self.respond(prompt, **options)
            try:
                return extract_json(raw)
            except (GatewayError, ValueError) as exc:
                if record_path is not None:
                    record = json.loads(record_path.read_text()) if record_path.is_file() else {"rawText": raw}
                    record["parseError"] = str(exc)
                    _save_response_record(record_path, record)
                logging.getLogger(__name__).warning("Model JSON parsing failed on attempt %s/%s: %s",
                                                    attempt + 1, json_retries + 1, exc)
                if attempt == json_retries:
                    raise GatewayJSONError(str(exc), raw_text=raw, attempts=attempt + 1) from exc
                prompt = text + "\nThe previous response could not be parsed: " + str(exc)
                prompt += ("\nReturn one complete, valid JSON value covering every requested item. "
                           "Escape quotation marks and line breaks inside strings. "
                           "Include all closing brackets. Do not include commentary or Markdown fences.")
