// Kiểm thử khối JS "LỜI NHẮC XUNG ĐỘT CHÉO" của admin.html bằng Node + DOM giả (không cần trình duyệt).
// Chạy: node tests/ui_xdcheo.js frontend_dev/admin.html   (thoát != 0 nếu có lỗi)
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync(process.argv[2], 'utf8');
const block = html.match(/\/\/ ============ LỜI NHẮC XUNG ĐỘT CHÉO[\s\S]*?(?=\/\/ ============ UPLOAD BẢNG)/);
assert(block, 'không tìm thấy khối JS lời nhắc');
const escLine = html.match(/function escHtml\(s\)\{[^\n]*\}/);
assert(escLine, 'không tìm thấy escHtml');

function chay(items, httpStatus = 200) {
  const els = {};
  const el = id => els[id] || (els[id] = { id, style: {}, innerHTML: '', textContent: '' });
  const toasts = [], opened = [], calls = [], clicked = [];
  const sandbox = {
    document: { getElementById: el, querySelector: q => ({ click() { clicked.push(q); } }) },
    getCfg: () => ({ adminUrl: 'http://admin', apiKey: 'KEY' }),
    ICON: { check: '✓' },
    showToast: (m, o) => toasts.push([m, o]),
    openTableEditor: (...a) => opened.push(a),
    fetch: async (url, opts) => {
      calls.push([url, opts && opts.body ? JSON.parse(opts.body) : null, opts && opts.headers]);
      if (url.endsWith('/admin/cross-reminders'))
        return { ok: httpStatus === 200, status: httpStatus, json: async () => ({ ok: true, items }) };
      if (url.endsWith('/confirm')) return { ok: true, status: 200, json: async () => ({ ok: true }) };
      if (url.endsWith('/recheck'))
        return { ok: true, status: 200, json: async () => ({ ok: true, ket_qua: [{ reminder_id: 'x', ket_qua: sandbox._kq }] }) };
      throw new Error('url lạ ' + url);
    },
    console, setTimeout,
  };
  vm.createContext(sandbox);
  vm.runInContext(escLine[0] + '\n' + block[0], sandbox);
  return { sandbox, els, toasts, opened, calls, clicked };
}

const BAN_GHI = { reminder_id: 'cw_a1', base_name: 'VB_moi', table: 'nganh', pk_value: '7480201', cot: 'hoc_phi',
  ten_thuc_the: 'CNTT', gia_tri_bang: '500', gia_tri_van_ban: '600', trich_dan: '600 nghìn', muc: 'ban_ghi', trang_thai: 'cho_xu_ly' };
const TAI_LIEU = { reminder_id: 'cw_b2', base_name: 'VB_khac', table: null, pk_value: null, cot: null,
  trich_dan: 'x', muc: 'tai_lieu', trang_thai: 'cho_xu_ly' };
const XSS = { ...BAN_GHI, reminder_id: 'cw_c3', base_name: '<img src=x onerror=alert(1)>', trich_dan: '"><script>bad()</script>' };

(async () => {
  // 1. không có lời nhắc -> ẩn thẻ và chip
  let t = chay([]);
  await t.sandbox.loadCrossReminders();
  assert.strictEqual(t.els['cross-reminder-card'].style.display, 'none');
  assert.strictEqual(t.els['cross-reminder-chip'].style.display, 'none');

  // 2. có lời nhắc: hiện thẻ + chip, gửi API key, lọc đúng endpoint
  t = chay([BAN_GHI, TAI_LIEU]);
  await t.sandbox.loadCrossReminders();
  assert.strictEqual(t.els['cross-reminder-card'].style.display, 'block');
  assert.strictEqual(t.els['cross-reminder-chip'].style.display, 'block');
  assert(t.els['cross-reminder-count'].textContent.includes('2'));
  assert.strictEqual(t.calls[0][2]['X-API-Key'], 'KEY');
  const out = t.els['cross-reminder-list'].innerHTML;
  assert(out.includes('VB_moi') && out.includes('7480201') && out.includes('hoc_phi'));
  assert(out.includes('500') && out.includes('600'));

  // 3. mức bản ghi có nút mở bảng; mức tài liệu thì KHÔNG (không điều hướng bản ghi suy đoán)
  const rows = out.split('class="decision-row"').slice(1);
  assert.strictEqual(rows.length, 2);
  assert(rows[0].includes('Mở bảng tại bản ghi này'));
  assert(!rows[1].includes('Mở bảng tại bản ghi này'));
  assert(rows[1].includes('mức tài liệu') && rows[1].includes('tự kiểm tra'));
  assert(rows[0].includes('Admin đã sửa') && rows[1].includes('Admin đã sửa'));

  // 4. mở bảng đúng bản ghi; tài liệu thì bị chặn
  t.sandbox.moBanGhiLoiNhac('cw_a1');
  assert.deepStrictEqual(t.opened, [['nganh', false, '7480201']]);
  t.sandbox.moBanGhiLoiNhac('cw_b2');
  assert.strictEqual(t.opened.length, 1);

  // 5. escape HTML (chống chèn mã)
  t = chay([XSS]);
  await t.sandbox.loadCrossReminders();
  const x = t.els['cross-reminder-list'].innerHTML;
  assert(!x.includes('<img src=x') && !x.includes('<script>bad'), 'HTML không được escape');

  // 6. mở lại (mo_lai) hiện nhãn cảnh báo
  t = chay([{ ...BAN_GHI, trang_thai: 'mo_lai' }]);
  await t.sandbox.loadCrossReminders();
  assert(t.els['cross-reminder-list'].innerHTML.includes('vẫn còn xung đột'));

  // 7. "Admin đã sửa": gọi confirm rồi recheck theo thứ tự, đúng id; thông báo theo kết quả
  for (const [kq, kind, text] of [['da_giai_quyet', 'ok', 'đã được giải quyết'], ['mo_lai', 'error', 'VẪN CÒN']]) {
    t = chay([BAN_GHI]);
    t.sandbox._kq = kq;
    await t.sandbox.loadCrossReminders();
    await t.sandbox.adminDaSuaLoiNhac('cw_a1');
    const urls = t.calls.map(c => c[0].replace('http://admin', ''));
    assert.deepStrictEqual(urls.slice(0, 3), ['/admin/cross-reminders', '/admin/cross-reminders/confirm', '/admin/cross-reminders/recheck']);
    assert.deepStrictEqual(t.calls[1][1], { ids: ['cw_a1'] });
    assert.deepStrictEqual(t.calls[2][1], { ids: ['cw_a1'] });
    assert.strictEqual(t.toasts.length, 1);
    assert.strictEqual(t.toasts[0][1].kind, kind); assert(t.toasts[0][0].includes(text), t.toasts[0][0]);
    assert.strictEqual(t.calls[t.calls.length - 1][0], 'http://admin/admin/cross-reminders', 'phải tải lại danh sách sau khi xử lý');
  }

  // 8. lỗi HTTP khi tải danh sách -> không ném lỗi, giữ nguyên giao diện
  t = chay([BAN_GHI], 500);
  await t.sandbox.loadCrossReminders();
  assert.notStrictEqual(t.els['cross-reminder-card'].style.display, 'block');
  assert.strictEqual(t.els['cross-reminder-list'], undefined, 'không được render khi tải lỗi');

  // 9. nút chip mở subtab bảng
  t = chay([BAN_GHI]);
  t.sandbox.moTabBang();
  assert.deepStrictEqual(t.clicked, ['.adm-subnav button[data-subtab="tables"]']);

  console.log('ui_xdcheo.js: tất cả kiểm tra đạt');
})().catch(e => { console.error('FAIL:', e.message); process.exit(1); });
