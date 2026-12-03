import asyncio
import logging

from google import genai
from google.genai import types

from shared.config import settings

logger = logging.getLogger(__name__)


async def extrair_texto_da_imagem_async(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
) -> str:
    """
    Usa o modelo multimodal do Gemini via SDK oficial google-genai para transcrever uma imagem de redação.
    """
    if not settings.GOOGLE_API_KEY:
        raise RuntimeError("GOOGLE_API_KEY não configurada para OCR.")

    try:
        client = genai.Client(api_key=settings.GOOGLE_API_KEY)

        prompt = (
            "Você é um especialista em transcrição de manuscritos. "
            "Sua tarefa é transcrever fielmente esta redação para texto digital. "
            "REGRAS:\n"
            "1. Mantenha os parágrafos originais.\n"
            "2. Preserve a pontuação e ortografia exata (mesmo se houver erros).\n"
            "3. NÃO adicione nenhum comentário seu, apenas o texto da redação.\n"
            "4. Se houver partes ilegíveis, tente inferir pelo contexto ou use [ilegível].\n"
            "5. Se a imagem não for uma redação ou estiver em branco, retorne apenas: [ERRO: IMAGEM INVÁLIDA]"
        )

        part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)

        logger.info("Enviando imagem para transcrição via Gemini Vision (%s)...", mime_type)
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=settings.LLM_MODEL,
                contents=[prompt, part],
            ),
            timeout=45.0,
        )

        texto_extraido = (response.text or "").strip()

        if not texto_extraido or "[ERRO: IMAGEM INVÁLIDA]" in texto_extraido:
            raise ValueError("A imagem enviada não parece ser uma redação válida.")

        return texto_extraido

    except TimeoutError:
        logger.error("Timeout na extração OCR após 45.0s.")
        raise
    except Exception as e:
        logger.error("Erro na extração OCR: %s", e)
        raise
