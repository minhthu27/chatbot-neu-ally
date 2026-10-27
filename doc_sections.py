"""[cautruc] Cấu trúc mục của tài liệu (đường dẫn tiêu đề H1–H6) dựng lúc nạp chỉ mục — KHÔNG cần chia lại chunk.

Nguồn tín hiệu (đều từ dữ liệu): metadata H1–H3 của bộ chia MarkdownHeaderTextSplitter (chuong_hoac_muc / dieu / muc_con)
+ các dòng tiêu đề '#'…'######' còn nằm trong nội dung chunk (strip_headers=False), duyệt theo THỨ TỰ TÀI LIỆU.
Mỗi chunk có đường dẫn mục (vd TRƯỜNG CÔNG NGHỆ › KHOA CÔNG NGHỆ THÔNG TIN › CÔNG NGHỆ THÔNG TIN (ĐHCQ) › CƠ HỘI NGHỀ
NGHIỆP); mỗi nút mục biết các chunk thuộc nó và tên các mục con trực tiếp.

Dùng cho: nhãn ngữ cảnh đưa LLM (biết đoạn thuộc chương trình nào), chèn đoạn của đúng mục khi câu hỏi nêu tên mục,
liệt kê mục con ("Khoa X có những ngành nào"). Tiêu đề lặp ở nhiều nơi (CHƯƠNG TRÌNH ĐÀO TẠO, CƠ HỘI NGHỀ NGHIỆP…) là
tên LOẠI mục, không phải tên riêng -> không dùng để khớp câu hỏi; tiêu đề H1 lặp ≥ 3 lần trong 1 tài liệu (tiêu đề trang)
bị bỏ qua."""
import re
from collections import defaultdict

HEADER_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_META_LEVELS = (("chuong_hoac_muc", 1), ("dieu", 2), ("muc_con", 3))
_NUMBERED_RE = re.compile(r"\d|^(?:[ivxlc]+)\b|\b(?:[ivxlc]+)$")


def clean_title(t) -> str:
    t = re.sub(r"[*_`]+", "", str(t or "")).strip()
    return re.sub(r"\s+", " ", t)


def title_key(t: str, norm) -> str:
    """Khóa so khớp: bỏ dấu/thường hóa, bỏ phần trong ngoặc ("(ĐHCQ)", "(E-BDB, CTTA)") và phần sau " — " (tên tiếng Anh)."""
    t = clean_title(t)
    t = re.split(r"\s+[—–]\s+", t)[0]
    t = re.sub(r"\([^)]*\)", " ", t)
    t = norm(t).lower()
    t = re.sub(r"[^\w\s&]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


class SectionIndex:
    def __init__(self, by_source: dict, norm, max_title_nodes: int = 3, entity_keys=frozenset()):
        """by_source: {source_file: [Document theo thứ tự tài liệu]}; norm: hàm bỏ dấu (normalize_vn); entity_keys [p1p4]:
        title_key của TÊN thực thể các bảng (không phải bảng người) — chỉ các tiêu đề này được nới quy tắc tên riêng."""
        self.norm = norm
        self.path = {}                         # chunk_id -> tuple tiêu đề (đường dẫn tại đầu nội dung chunk)
        self.nodes = {}                        # (source, path) -> {"title", "chunks": [cid], "children": [title]}
        self.by_key = defaultdict(list)        # title_key -> [(source, path)]
        self.n_chunks = {sf: len(docs) for sf, docs in by_source.items()}
        for sf, docs in by_source.items():
            self._build_source(sf, docs)
        # tiêu đề là TÊN RIÊNG: xuất hiện ở ≤ max_title_nodes nút, không chứa số / số La Mã (Điều 5, Chương II…), không phải
        # tên LOẠI mục lặp dưới các mục cha anh em ("Chứng chỉ" dưới mỗi giảng viên, "CƠ HỘI NGHỀ NGHIỆP" dưới mỗi ngành)
        # chỉ nút là MỤC CHỨA (có mục con: chương trình, khoa, giảng viên…) và không bao trùm > 50% tài liệu (tiêu đề cấp tài
        # liệu); mục lá kiểu "Sứ mệnh", "Học phí" là tên loại nội dung, không phải tên riêng
        # [p1p4] match_keys: với tiêu đề TRÙNG TÊN THỰC THỂ của bảng (entity_keys): (1) trần max_title_nodes chỉ đếm MỤC
        # CHỨA (mục lá cùng tên, vd học phần "Kinh tế số" trong danh sách học phần, không làm tên chương trình "KINH TẾ SỐ
        # (CTTA)" mất tư cách tên riêng); (2) các mục anh em CÙNG MỘT CHA chỉ khác phần trong ngoặc ("KINH TẾ QUỐC TẾ (ĐHCQ)" /
        # "(CTTA)") là biến thể của một tên riêng. Tiêu đề khác ("CƠ HỘI NGHỀ NGHIỆP", "QUY CHẾ") giữ quy tắc cautruc.
        # match_keys_legacy = quy tắc cautruc cho mọi tiêu đề (A/B).
        self.match_keys_legacy, self._relaxed = {}, {}
        for k, v in self.by_key.items():
            if not k or _NUMBERED_RE.search(k):
                continue
            ok = [n for n in v if self.nodes[n]["children"]
                  and len(self.nodes[n]["chunks"]) <= 0.5 * max(1, self.n_chunks.get(n[0], 0))]
            if not ok:
                continue
            if len(v) <= max_title_nodes and not self._repeated_under_siblings(v):
                self.match_keys_legacy[k] = ok
                continue
            cont = [n for n in v if self.nodes[n]["children"]]
            if len(cont) <= max_title_nodes and not self._repeated_under_siblings(cont, distinct_parents=True):
                self._relaxed[k] = ok
        self.set_entity_keys(entity_keys)

    def set_entity_keys(self, entity_keys):
        """[p1p4] Đặt lại tập tên thực thể (registry đổi: thêm bảng / đổi dữ liệu) — không cần dựng lại chỉ mục."""
        self.entity_keys = frozenset(entity_keys or ())
        self.match_keys = dict(self.match_keys_legacy)
        self.match_keys.update({k: v for k, v in self._relaxed.items() if k in self.entity_keys})

    @staticmethod
    def _repeated_under_siblings(nodes, distinct_parents: bool = False) -> bool:
        seen = {}
        for sf, path in nodes:
            if len(path) < 2:
                continue
            k = (sf, len(path), path[:-2])           # cùng tài liệu, cùng cấp, cha cùng một mục ông
            if k in seen and (not distinct_parents or seen[k] != path[-2]):
                return True
            seen.setdefault(k, path[-2])
        return False

    # ---- dựng ----
    def _build_source(self, sf, docs):
        h1_count = defaultdict(int)
        for d in docs:
            for line in (d.page_content or "").splitlines():
                m = HEADER_RE.match(line.strip())
                if m and len(m.group(1)) == 1:
                    h1_count[clean_title(m.group(2))] += 1
        noise = {t for t, n in h1_count.items() if n >= 3}
        stack = [None] * 6

        def cur():
            return tuple(t for t in stack if t)

        def push(level, title, cid):
            stack[level - 1] = title
            for i in range(level, 6):
                stack[i] = None
            self._add(sf, cur(), cid)

        for d in docs:
            md, cid = d.metadata or {}, d.metadata.get("chunk_id")
            meta = [clean_title(md.get(k)) or None for k, _ in _META_LEVELS]
            if any(meta):
                for (_, lvl), want in zip(_META_LEVELS, meta):
                    if want in noise:
                        continue
                    if want != stack[lvl - 1]:
                        stack[lvl - 1] = want
                        for i in range(lvl, 6):
                            stack[i] = None
            start = None
            for line in (d.page_content or "").splitlines():
                s = line.strip()
                if not s:
                    continue
                m = HEADER_RE.match(s)
                if m:
                    title = clean_title(m.group(2))
                    if title and title not in noise:
                        push(len(m.group(1)), title, cid)
                elif start is None:
                    start = cur()
            p = start if start is not None else cur()
            self.path[cid] = p
            for i in range(1, len(p) + 1):
                self._add(sf, p[:i], cid)

    def _add(self, sf, path, cid):
        if not path:
            return
        key = (sf, path)
        n = self.nodes.get(key)
        if n is None:
            n = self.nodes[key] = {"title": path[-1], "chunks": [], "children": []}
            self.by_key[title_key(path[-1], self.norm)].append(key)
            if len(path) > 1:
                parent = self.nodes.get((sf, path[:-1]))
                if parent is not None and path[-1] not in parent["children"]:
                    parent["children"].append(path[-1])
        if cid and cid not in n["chunks"]:
            n["chunks"].append(cid)

    # ---- dùng ----
    def subtree_words(self, node) -> set:
        """Từ (bỏ dấu) trong tiêu đề của mọi mục con cháu của nút (vd "học", "phần", "kỳ", "nghề", "nghiệp") — cho biết mục
        ấy NÓI về chủ đề nào; cache theo nút."""
        cache = self.__dict__.setdefault("_subtree_cache", {})
        if node not in cache:
            sf, path = node
            n = len(path)
            ws = set()
            for (sf2, p2) in self.nodes:
                if sf2 == sf and len(p2) > n and p2[:n] == path:
                    ws |= set(title_key(p2[-1], self.norm).split())
            cache[node] = ws
        return cache[node]

    def label(self, cid, max_nodes: int = 3) -> str:
        return " › ".join(self.path.get(cid, ())[-max_nodes:])

    def mentioned(self, question: str, single_word_ok=None, legacy: bool = False) -> list:
        """[(title_key, [node])] tiêu đề (tên riêng) xuất hiện trọn trong câu hỏi, dài trước, không chồng lấn.
        Tiêu đề 1 từ chỉ nhận khi single_word_ok(word_before) đúng (vd đứng sau danh từ loại "ngành", "khoa")."""
        question = re.sub(r"\([^)]*\)", " ", question or "")      # viết tắt đã mở rộng "Khoa học dữ liệu (KHDL) và…" chen giữa tiêu đề
        q = " " + re.sub(r"\s+", " ", re.sub(r"[^\w\s&]", " ", self.norm(question).lower())).strip() + " "
        taken, out = [], []
        keys = self.match_keys_legacy if legacy else self.match_keys
        for k in sorted(keys, key=len, reverse=True):
            pos = q.find(" " + k + " ")
            if pos < 0:
                continue
            span = (pos, pos + len(k) + 1)
            if any(a < span[1] and span[0] < b for a, b in taken):
                continue
            if " " not in k:
                before = q[:pos].split()[-1:] or [""]
                if not (single_word_ok and single_word_ok(before[0])):
                    continue
            taken.append(span)
            out.append((k, keys[k]))
        return out
