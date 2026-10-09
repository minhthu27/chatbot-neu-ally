// =====================================================================================================================
// NEU-Ally ("Thông tin NEU New") — bản tích hợp cho NEUAI: thay cho backend/src/services/agents/neu.agent.ts
// Giữ nguyên tên export (NEU_INFO_TOOL_NAME, askNeuInfo, neuInfoHasData, neuInfoLooksEmpty, neuTool) — chỗ gọi cũ vẫn chạy.
//
// Thay đổi so với bản cũ:
//   1. Gửi session_id CỐ ĐỊNH theo cuộc trò chuyện NEUAI (trước: `neu_${Date.now()}` — mỗi câu 1 phiên → 8018 không nhớ câu trước)
//      + user_id của người dùng NEUAI → 8018 hiểu câu nối tiếp ("còn 2024 thì sao?", "thầy ấy dạy môn gì?").
//   2. Header X-Client-Key (biến môi trường NEU_ALLY_CLIENT_KEY) → 8018 coi NEUAI là client tin cậy: nhớ ngữ cảnh theo từng
//      người dùng NEUAI, KHÔNG bị "mời đăng nhập", giới hạn tốc độ theo từng người (không phải 15 câu/phút cho cả hệ thống).
//   3. Gửi `history` (tối đa 3 câu hỏi trước của người dùng) → nếu 8018 vừa khởi động lại vẫn hiểu câu nối tiếp.
//   4. Dùng meta.answer_status (ok | no_result | clarify | needs_login | refused) để quyết định có dữ liệu hay không,
//      thay cho đoán bằng regex trên chữ trả lời (regex cũ giữ làm dự phòng khi 8018 bản cũ).
//   5. Bỏ lần gọi GET /metadata trước MỖI câu (8018 không cần model_id từ metadata) → bớt 1 vòng mạng mỗi câu.
// Biến môi trường mới: NEU_ALLY_CLIENT_KEY (khóa do quản trị NEU-Ally cấp qua kênh riêng — KHÔNG commit vào git).
// =====================================================================================================================
import { tool } from '@openai/agents';
import { z } from 'zod';
import axios from 'axios';

export const NEU_INFO_TOOL_NAME = 'Thông tin NEU New';

export type NeuAnswerStatus = 'ok' | 'no_result' | 'clarify' | 'needs_login' | 'refused';

export interface NeuAskOptions {
  /** id cuộc trò chuyện NEUAI (req.body.sessionId) — CỐ ĐỊNH trong suốt cuộc trò chuyện */
  sessionId?: string;
  /** id người dùng NEUAI (req.user.id) — để 2 người không lẫn ngữ cảnh; 8018 chỉ lưu bản băm */
  userId?: string;
  /** các câu hỏi TRƯỚC của người dùng trong cuộc trò chuyện (chỉ chữ, mới nhất ở cuối) — dự phòng khi 8018 mất trạng thái */
  history?: string[];
}

export interface NeuAskResult {
  text: string;
  status: NeuAnswerStatus | 'error';
  /** câu hỏi mà 8018 đã hiểu (khi câu nối tiếp được giải ngữ cảnh), vd "Điểm chuẩn ngành CNTT năm 2024" */
  resolvedQuestion?: string;
  citations?: unknown[];
}

function neuInfoBaseUrl(): string {
  const url =
    process.env.NEU_ALLY_BASE_URL ||
    (process.env.NODE_ENV === 'production'
      ? 'http://host.docker.internal:8018'
      : 'http://101.96.66.222:8018');
  return url.replace(/\/$/, '');
}

export function neuInfoLooksEmpty(text: string): boolean {
  const raw = String(text || '')
    .replace(/\n+Kết quả được tạo bởi:.*$/i, '')
    .trim();
  if (!raw) return true;
  return (
    /^no data found\.?$/i.test(raw) ||
    /data check failed/i.test(raw) ||
    /neu check failed/i.test(raw) ||
    /temporarily unavailable/i.test(raw) ||
    /không (có|tìm thấy|thấy) (kết quả|dữ liệu|thông tin)/i.test(raw)
  );
}

export function neuInfoHasData(text: string): boolean {
  return !neuInfoLooksEmpty(text);
}

/** Gọi 8018, trả về kết quả CÓ CẤU TRÚC. Dùng hàm này ở chỗ mới; askNeuInfo() bên dưới giữ tương thích chỗ gọi cũ. */
export async function askNeuInfoDetailed(prompt: string, opts: NeuAskOptions = {}): Promise<NeuAskResult> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const key = process.env.NEU_ALLY_CLIENT_KEY;
  if (key) headers['X-Client-Key'] = key;

  const body: Record<string, unknown> = {
    // cố định theo cuộc trò chuyện; thiếu sessionId (gọi lẻ) thì mới tạo phiên dùng 1 lần như trước
    session_id: opts.sessionId ? `neuai_${opts.sessionId}` : `neu_${Date.now()}`,
    user_id: opts.userId ? String(opts.userId) : 'neu_user',
    model_id: 'neu-ally',
    prompt,
    context: '',
  };
  if (opts.history && opts.history.length) {
    body.history = opts.history.filter((q) => typeof q === 'string' && q.trim()).slice(-3);
  }

  try {
    const response = await axios.post(`${neuInfoBaseUrl()}/ask`, body, { headers, timeout: 60000 });
    const r = response.data || {};
    const text: string = r.content_markdown || r.answer || r.text || r.content || '';
    const status = (r.meta && r.meta.answer_status) as NeuAnswerStatus | undefined;
    return {
      text: text || 'No data found.',
      // 8018 bản cũ chưa có answer_status → đoán bằng regex như trước
      status: status || (neuInfoHasData(text) ? 'ok' : 'no_result'),
      resolvedQuestion: r.meta?.resolved_question,
      citations: r.citations,
    };
  } catch (error: any) {
    // 401 invalid_client_key: sai NEU_ALLY_CLIENT_KEY; 429: quá nhiều câu/phút của 1 người dùng
    console.error('NEU-Ally /ask error:', error?.response?.status, error?.response?.data?.code || error?.message);
    return { text: 'The service is temporarily unavailable.', status: 'error' };
  }
}

/** Tương thích chỗ gọi cũ: askNeuInfo(prompt) vẫn chạy; truyền thêm opts để có nhớ ngữ cảnh. */
export async function askNeuInfo(prompt: string, opts: NeuAskOptions = {}): Promise<string> {
  const r = await askNeuInfoDetailed(prompt, opts);
  return r.text;
}

/** true khi 8018 có câu trả lời dùng được (status ok / clarify / refused / needs_login) — no_result / error thì chuyển công cụ khác. */
export function neuResultHasData(r: NeuAskResult): boolean {
  return r.status !== 'no_result' && r.status !== 'error';
}

export const neuTool = tool({
  name: NEU_INFO_TOOL_NAME,
  description:
    'Search campus information about Đại học Kinh tế Quốc dân: admissions, scores, programs, and general NEU facts (HTTP NEU /ask). ' +
    'Pass the user question as a COMPLETE, self-contained question (include the program / lecturer / year mentioned earlier).',
  parameters: z.object({
    prompt: z
      .string()
      .min(1, 'Prompt cannot be empty')
      .describe('The complete, self-contained question to answer'),
  }),
  async execute({ prompt }) {
    // Công cụ được tác tử gọi không có sessionId → nhờ tác tử viết câu đầy đủ (mô tả ở trên); chỗ gọi trực tiếp trong
    // agentControllers.ts dùng askNeuInfoDetailed(..., { sessionId, userId, history }) để có nhớ ngữ cảnh.
    const r = await askNeuInfoDetailed(prompt);
    return r.status === 'error' ? 'Data check failed. The service may be temporarily unavailable.' : r.text;
  },
  errorFunction: (_context, error) => {
    console.error('NEU API error:', error);
    return 'NEU check failed. The service may be temporarily unavailable.';
  },
});
