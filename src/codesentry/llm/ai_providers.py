"""AI Provider Integration for Code Review.

Supports multiple AI providers:
- Google Gemini (gemini-1.5-flash, gemini-1.5-pro)
- OpenAI (gpt-4, gpt-3.5-turbo)
- Anthropic Claude (claude-3-opus, claude-3-sonnet)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Any

# Lazy imports to avoid requiring all SDKs
try:
    import google.generativeai as genai
    HAS_GEMINI = True
except ImportError:
    HAS_GEMINI = False

try:
    import openai
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

try:
    import anthropic
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False


class AIProvider(str, Enum):
    """Supported AI providers."""
    GEMINI = "gemini"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    NONE = "none"


@dataclass
class AIResponse:
    """Unified AI response."""
    content: str
    provider: str
    model: str
    tokens_used: int = 0
    finish_reason: str | None = None


class AIClient:
    """Unified AI client that supports multiple providers."""
    
    def __init__(
        self,
        provider: str = "gemini",
        model: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ):
        """Initialize AI client.
        
        Args:
            provider: AI provider (gemini, openai, anthropic)
            model: Specific model name (optional, uses defaults)
            api_key: API key (optional, reads from env)
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens in response
        """
        self.provider = AIProvider(provider.lower())
        self.temperature = temperature
        self.max_tokens = max_tokens
        
        # Set default models
        default_models = {
            AIProvider.GEMINI: "gemini-1.5-flash",
            AIProvider.OPENAI: "gpt-4-turbo-preview",
            AIProvider.ANTHROPIC: "claude-3-sonnet-20240229",
        }
        self.model = model or default_models.get(self.provider, "")
        
        # Get API keys
        self.api_key = api_key or self._get_api_key()
        
        # Initialize provider
        self._init_provider()
    
    def _get_api_key(self) -> str | None:
        """Get API key from environment."""
        env_keys = {
            AIProvider.GEMINI: "GOOGLE_API_KEY",
            AIProvider.OPENAI: "OPENAI_API_KEY",
            AIProvider.ANTHROPIC: "ANTHROPIC_API_KEY",
        }
        key_name = env_keys.get(self.provider)
        if key_name:
            return os.getenv(key_name)
        return None
    
    def _init_provider(self) -> None:
        """Initialize the provider client."""
        if self.provider == AIProvider.GEMINI:
            if not HAS_GEMINI:
                raise ImportError("google-generativeai not installed. Run: pip install google-generativeai")
            if not self.api_key:
                raise ValueError("GOOGLE_API_KEY environment variable not set")
            genai.configure(api_key=self.api_key)
            self.client = genai.GenerativeModel(self.model)
        
        elif self.provider == AIProvider.OPENAI:
            if not HAS_OPENAI:
                raise ImportError("openai not installed. Run: pip install openai")
            if not self.api_key:
                raise ValueError("OPENAI_API_KEY environment variable not set")
            self.client = openai.OpenAI(api_key=self.api_key)
        
        elif self.provider == AIProvider.ANTHROPIC:
            if not HAS_ANTHROPIC:
                raise ImportError("anthropic not installed. Run: pip install anthropic")
            if not self.api_key:
                raise ValueError("ANTHROPIC_API_KEY environment variable not set")
            self.client = anthropic.Anthropic(api_key=self.api_key)
        
        else:
            self.client = None
    
    def analyze_code(self, code: str, filename: str, context: str = "") -> AIResponse:
        """Analyze code for security and quality issues.
        
        Args:
            code: Source code to analyze
            filename: Name of the file
            context: Additional context about the code
            
        Returns:
            AIResponse with analysis results
        """
        prompt = self._build_review_prompt(code, filename, context)
        return self.generate(prompt)
    
    def analyze_pr_diff(self, diff: str, pr_title: str, pr_description: str = "") -> AIResponse:
        """Analyze a pull request diff.
        
        Args:
            diff: Git diff content
            pr_title: Pull request title
            pr_description: Pull request description
            
        Returns:
            AIResponse with PR review
        """
        prompt = f"""Analyze this pull request for security vulnerabilities, code quality issues, and best practices.

Pull Request Title: {pr_title}
Description: {pr_description or 'No description'}

Diff:
```diff
{diff}
```

Provide a detailed review covering:
1. Security vulnerabilities (SQL injection, XSS, auth issues, etc.)
2. Code quality issues (complexity, maintainability, performance)
3. Best practice violations
4. Potential bugs or edge cases
5. Suggestions for improvement

Format your response as JSON with this structure:
{{
  "summary": "Brief overview of the changes",
  "security_score": 0-100,
  "findings": [
    {{
      "severity": "critical|high|medium|low|info",
      "category": "security|quality|performance|style",
      "title": "Brief title",
      "description": "Detailed description",
      "file": "filename",
      "line": line_number,
      "recommendation": "How to fix it"
    }}
  ],
  "positive_aspects": ["things done well"],
  "overall_recommendation": "approve|request_changes|comment"
}}
"""
        return self.generate(prompt)
    
    def _build_review_prompt(self, code: str, filename: str, context: str) -> str:
        """Build code review prompt."""
        return f"""Analyze this code file for security vulnerabilities and code quality issues.

Filename: {filename}
{f'Context: {context}' if context else ''}

Code:
```
{code}
```

Identify:
1. Security vulnerabilities (injections, auth issues, secrets, etc.)
2. Code smells and anti-patterns
3. Performance issues
4. Maintainability concerns
5. Best practice violations

Format response as JSON:
{{
  "findings": [
    {{
      "severity": "critical|high|medium|low|info",
      "category": "security|quality|performance|style",
      "title": "Brief title",
      "description": "Detailed explanation",
      "line_start": line_number,
      "line_end": line_number,
      "recommendation": "How to fix",
      "confidence": 0.0-1.0
    }}
  ]
}}
"""
    
    def generate(self, prompt: str) -> AIResponse:
        """Generate AI response.
        
        Args:
            prompt: Input prompt
            
        Returns:
            AIResponse with generated content
        """
        if self.provider == AIProvider.NONE:
            return AIResponse(
                content="AI analysis disabled",
                provider="none",
                model="none"
            )
        
        if self.provider == AIProvider.GEMINI:
            return self._generate_gemini(prompt)
        elif self.provider == AIProvider.OPENAI:
            return self._generate_openai(prompt)
        elif self.provider == AIProvider.ANTHROPIC:
            return self._generate_anthropic(prompt)
        
        raise ValueError(f"Unsupported provider: {self.provider}")
    
    def _generate_gemini(self, prompt: str) -> AIResponse:
        """Generate with Google Gemini."""
        generation_config = {
            "temperature": self.temperature,
            "max_output_tokens": self.max_tokens,
        }
        
        response = self.client.generate_content(
            prompt,
            generation_config=generation_config
        )
        
        return AIResponse(
            content=response.text,
            provider="gemini",
            model=self.model,
            tokens_used=response.usage_metadata.total_token_count if hasattr(response, 'usage_metadata') else 0,
            finish_reason=getattr(response.candidates[0], 'finish_reason', None) if response.candidates else None
        )
    
    def _generate_openai(self, prompt: str) -> AIResponse:
        """Generate with OpenAI."""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You are an expert code reviewer specializing in security and quality analysis."},
                {"role": "user", "content": prompt}
            ],
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        
        return AIResponse(
            content=response.choices[0].message.content,
            provider="openai",
            model=self.model,
            tokens_used=response.usage.total_tokens if response.usage else 0,
            finish_reason=response.choices[0].finish_reason if response.choices else None
        )
    
    def _generate_anthropic(self, prompt: str) -> AIResponse:
        """Generate with Anthropic Claude."""
        message = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        
        return AIResponse(
            content=message.content[0].text,
            provider="anthropic",
            model=self.model,
            tokens_used=message.usage.input_tokens + message.usage.output_tokens if hasattr(message, 'usage') else 0,
            finish_reason=message.stop_reason if hasattr(message, 'stop_reason') else None
        )


def get_ai_client(
    provider: str | None = None,
    model: str | None = None,
    **kwargs: Any
) -> AIClient:
    """Get AI client with environment defaults.
    
    Args:
        provider: AI provider (defaults to AI_PROVIDER env var or 'gemini')
        model: Model name (defaults to AI_MODEL env var or provider default)
        **kwargs: Additional arguments for AIClient
        
    Returns:
        Configured AIClient instance
    """
    provider = provider or os.getenv("AI_PROVIDER", "gemini")
    model = model or os.getenv("AI_MODEL")
    
    temperature = float(os.getenv("AI_TEMPERATURE", "0.3"))
    max_tokens = int(os.getenv("AI_MAX_TOKENS", "4096"))
    
    return AIClient(
        provider=provider,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs
    )
