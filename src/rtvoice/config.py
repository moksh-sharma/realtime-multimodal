from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    mock_backends: bool = True
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:1b"

    # End-to-end conversational SLA (user stops speaking → first audio out)
    e2e_budget_ms: int = 2500

    # Stage budgets (milliseconds) — see docs/LATENCY_BUDGET.md
    capture_buffer_ms: int = 80
    vad_detect_ms: int = 120
    network_ingress_ms: int = 40
    stt_partial_ms: int = 350
    stt_final_ms: int = 550
    intent_ms: int = 80
    llm_ttft_ms: int = 450
    llm_total_ms: int = 1800
    tts_first_chunk_ms: int = 200
    playback_buffer_ms: int = 60

    # Timeouts (hard cancel) — typically budget + slack
    stt_timeout_ms: int = 900
    llm_timeout_ms: int = 2200
    tts_timeout_ms: int = 1200
    e2e_timeout_ms: int = 4000

    # Degradation
    enable_streaming_stt: bool = True
    enable_streaming_llm: bool = True
    fallback_cache_enabled: bool = True

    @property
    def stage_budgets(self) -> dict[str, int]:
        return {
            "capture_buffer": self.capture_buffer_ms,
            "vad_detect": self.vad_detect_ms,
            "network_ingress": self.network_ingress_ms,
            "stt_partial": self.stt_partial_ms,
            "stt_final": self.stt_final_ms,
            "intent": self.intent_ms,
            "llm_ttft": self.llm_ttft_ms,
            "llm_total": self.llm_total_ms,
            "tts_first_chunk": self.tts_first_chunk_ms,
            "playback_buffer": self.playback_buffer_ms,
        }


def get_settings() -> Settings:
    return Settings()
