// Thử nhanh hợp đồng API NEU-Ally như NEUAI sẽ gọi (Node ≥ 18, không cần cài gói):
//   NEU_ALLY_BASE_URL=http://127.0.0.1:8923 NEU_ALLY_CLIENT_KEY=<khóa> node integration/neuai/smoke_test.mjs
// Không in khóa. Gửi eval:true (không ghi FAQ log) — NEUAI thật KHÔNG gửi eval.
const base = (process.env.NEU_ALLY_BASE_URL || 'http://127.0.0.1:8923').replace(/\/$/, '');
const key = process.env.NEU_ALLY_CLIENT_KEY || '';
const sessionId = 'smoke' + Date.now();
async function ask(prompt, history = []) {
  const headers = { 'Content-Type': 'application/json' };
  if (key) headers['X-Client-Key'] = key;
  const res = await fetch(`${base}/ask`, {
    method: 'POST', headers,
    body: JSON.stringify({ session_id: `neuai_${sessionId}`, user_id: 'smoke_user', model_id: 'neu-ally', prompt,
                           context: '', history, eval: true }),
  });
  const r = await res.json();
  return { http: res.status, status: r.meta?.answer_status, resolved: r.meta?.resolved_question,
           text: (r.content_markdown || r.error || '').slice(0, 90).replace(/\n/g, ' ') };
}
const turns = ['Điểm chuẩn ngành Công nghệ thông tin năm 2025 là bao nhiêu?', 'còn 2024 thì sao', 'Thế năm 2023?'];
const hist = [];
let ok = true;
for (const q of turns) {
  const r = await ask(q, hist.slice(-3));
  console.log(`> ${q}\n  HTTP ${r.http} · answer_status=${r.status} · hiểu là: ${r.resolved ?? '(câu độc lập)'}\n  ${r.text}`);
  hist.push(q);
  if (r.http !== 200) ok = false;
}
const last = await ask('còn 2024 thì sao');
ok = ok && /Công nghệ thông tin/.test(last.resolved || '');
console.log(ok ? 'KẾT QUẢ: ĐẠT (nhớ ngữ cảnh qua session_id cố định)' : 'KẾT QUẢ: CHƯA ĐẠT — kiểm khóa / session_id');
process.exit(ok ? 0 : 1);
