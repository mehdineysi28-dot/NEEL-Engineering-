export function parseThinkBlocks(text: string): { thinking: string; content: string; isThinking: boolean } {
  const OPEN = '<think>'
  const CLOSE = '</think>'
  const start = text.indexOf(OPEN)
  if (start === -1) return { thinking: '', content: text, isThinking: false }
  const end = text.indexOf(CLOSE)
  if (end === -1) {
    return {
      thinking: text.slice(start + OPEN.length),
      content: text.slice(0, start).trimEnd(),
      isThinking: true,
    }
  }
  return {
    thinking: text.slice(start + OPEN.length, end),
    content: text.slice(end + CLOSE.length).trimStart(),
    isThinking: false,
  }
}

export function stripMarkdown(text: string): string {
  let out = text

  out = out.replace(/<think>[\s\S]*?<\/think>/g, '')
  out = out.replace(/```[\s\S]*?```/g, ' ')
  out = out.replace(/`([^`]+)`/g, '$1')
  out = out.replace(/<[^>]+>/g, ' ')
  out = out.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
  out = out.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
  out = out.replace(/https?:\/\/\S+/g, (url) => {
    const domain = url.replace('https://', '').replace('http://', '').split('/')[0].split('.')[0]
    return domain
  })
  out = out.replace(/^#{1,6}\s+/gm, '')
  out = out.replace(/(\*{1,3}|_{1,3})(.+?)\1/g, '$2')
  out = out.replace(/~~(.+?)~~/g, '$1')
  out = out.replace(/^>\s+/gm, '')
  out = out.replace(/^---+$/gm, '')
  out = out.replace(/^[-*+]\s+/gm, '· ')
  out = out.replace(/^\d+\.\s+/gm, '')
  out = out.replace(/\|/g, ' ')
  out = out.replace(/\(([^)]+)\)/g, (_match, content: string) => {
    const hasNonAlpha = /[^a-zA-ZáéíóúñüÁÉÍÓÚÑÜàèìòùÀÈÌÒÙâêîôûÂÊÎÔÛäëïöüÄËÏÖÜ .,!?:;]/.test(content)
    const isShort = content.split(/\s+/).length <= 2
    if (hasNonAlpha || isShort) return ''
    return `(${content})`
  })
  out = out.replace(/\s{2,}/g, ' ')
  out = out.replace(/\n{3,}/g, '. ')
  out = out.trim()

  return out
}

const CTX_SIZE_MAP: Record<string, number> = {
  'Qwen2.5-14B-Instruct': 32768,
  'Qwen2.5-7B-Instruct': 32768,
  'Qwen2.5-32B-Instruct': 32768,
  'Qwen2.5-72B-Instruct': 32768,
  'Qwen2.5-3B-Instruct': 32768,
  'Qwen2.5-1.5B-Instruct': 32768,
  'Qwen2.5-0.5B-Instruct': 32768,
  'Qwen3-14B': 32768,
  'Qwen3-8B': 32768,
  'Qwen3-4B': 32768,
  'Qwen3-1.7B': 32768,
  'Qwen3-0.6B': 32768,
  'Qwen3-30B': 32768,
  'Qwen3-235B': 32768,
  'Llama-3.1-8B': 131072,
  'Llama-3.1-70B': 131072,
  'Llama-3.2-1B': 131072,
  'Llama-3.2-3B': 131072,
  'Llama-3.3-70B': 131072,
  'Llama-4-Scout': 131072,
  'Mistral-7B': 32768,
  'Mixtral-8x7B': 32768,
  'DeepSeek-V3': 131072,
  'DeepSeek-V2': 131072,
  'DeepSeek-R1': 131072,
}

export function estimateContextSize(modelId: string): number {
  if (!modelId) return 8192
  for (const [prefix, size] of Object.entries(CTX_SIZE_MAP)) {
    if (modelId.startsWith(prefix)) return size
  }
  return 8192
}

export function tokenizeEstimate(text: string): number {
  return Math.ceil(text.length / 4)
}