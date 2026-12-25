"""Generate original, rule-checked chess exercises and a private-to-browser study plan."""
import argparse
import collections
import json
import random
from pathlib import Path
import chess

THEMES = {
    "defense": "Защита фигур",
    "hanging": "Взятие без потерь",
    "fork": "Коневые вилки",
    "lines": "Дальние атаки",
    "mate1": "Мат в один ход",
    "mate2": "Мат в два хода",
}
VALUES = {chess.PAWN:1, chess.KNIGHT:3, chess.BISHOP:3, chess.ROOK:5, chess.QUEEN:9, chess.KING:100}
PIECES = {chess.PAWN:"пешка",chess.KNIGHT:"конь",chess.BISHOP:"слон",chess.ROOK:"ладья",chess.QUEEN:"ферзь",chess.KING:"король"}

def mates(b):
    ans = []
    for m in list(b.legal_moves):
        if not b.gives_check(m):
            continue
        b.push(m)
        if b.is_checkmate():
            ans.append(m)
        b.pop()
    return ans

def capture_safe(b,m):
    b.push(m)
    safe = not any(r.to_square == m.to_square and b.is_capture(r) for r in b.legal_moves)
    b.pop()
    return safe

def threats(b):
    if b.is_check():
        return []
    x = b.copy(stack=False)
    x.turn = not b.turn
    x.ep_square = None
    return [m for m in x.legal_moves if x.is_capture(m)]

def mate2(b):
    ans, examples = [], {}
    for m in list(b.legal_moves):
        b.push(m)
        replies = list(b.legal_moves)
        ok = bool(replies)
        sample = None
        for r in replies:
            b.push(r)
            ms = mates(b)
            b.pop()
            if not ms:
                ok = False
                break
            if sample is None:
                sample = [m, r, ms[0]]
        b.pop()
        if ok:
            ans.append(m)
            examples[m.uci()] = sample
    return ans, examples

def fork_solutions(b):
    ans, lines = [], {}
    for m in list(b.legal_moves):
        if b.piece_type_at(m.from_square) != chess.KNIGHT or not b.gives_check(m):
            continue
        b.push(m)
        targets = [sq for sq in b.attacks(m.to_square) if b.piece_at(sq)
                   and b.color_at(sq)==b.turn and b.piece_type_at(sq) in (chess.ROOK,chess.QUEEN)]
        replies = list(b.legal_moves)
        for t in targets:
            if not replies:
                continue
            follow = chess.Move(m.to_square,t)
            ok = True
            for r in replies:
                b.push(r)
                works = (follow in b.legal_moves and b.is_capture(follow)
                         and b.piece_type_at(t) in (chess.ROOK,chess.QUEEN) and capture_safe(b,follow))
                b.pop()
                if not works:
                    ok = False
                    break
            if ok:
                ans.append(m)
                lines[m.uci()] = [m,replies[0],follow]
                break
        b.pop()
    return ans,lines

def encode(b, theme, level, answers, lines, prompt, hint, explanation, **extra):
    assert b.is_valid() and answers and all(m in b.legal_moves for m in answers)
    return dict(theme=theme, level=level, fen=b.fen(),
                legal=[m.uci() for m in b.legal_moves],
                answers=[m.uci() for m in answers],
                answer_san={m.uci():b.san(m) for m in answers},
                lines={k:b.variation_san(v) for k,v in lines.items()},
                prompt=prompt,hint=hint,explanation=explanation,**extra)

def original(b,theme,level):
    if b.is_check() or b.is_game_over():
        return None
    legal=list(b.legal_moves)
    if theme=="mate1":
        a=mates(b)
        if not a:return None
        return encode(b,theme,level,a,{},"Поставь мат за один ход.","Проверь все шахи: может ли король уйти, закрыться или взять фигуру?",
                      "После этого шаха у соперника нет ни одного легального ответа.")
    if theme=="mate2":
        if mates(b):return None
        a,lines=mate2(b)
        if not a:return None
        return encode(b,theme,level,a,lines,"Найди первый ход форсированного мата в два хода.",
                      "Представь все возможные ответы соперника. Мат должен быть доступен после любого из них.",
                      "После первого хода любой легальный ответ соперника допускает мат в один ход.")
    if theme=="fork":
        a,lines=fork_solutions(b)
        if not a:return None
        return encode(b,theme,level,a,lines,"Конём объяви шах и одновременно выиграй ладью или ферзя.",
                      "Ищи поле коня, с которого он атакует короля и тяжёлую фигуру.",
                      "Король обязан ответить на шах, а конь затем выигрывает тяжёлую фигуру без немедленного ответного взятия.")
    if theme in ("hanging","lines"):
        c=[m for m in legal if b.is_capture(m) and not b.is_en_passant(m)
           and b.piece_type_at(m.to_square) in (chess.KNIGHT,chess.BISHOP,chess.ROOK,chess.QUEEN)
           and capture_safe(b,m)]
        if not c:return None
        value=max(VALUES[b.piece_type_at(m.to_square)] for m in c)
        a=[m for m in c if VALUES[b.piece_type_at(m.to_square)]==value]
        if theme=="lines":
            a=[m for m in a if b.piece_type_at(m.from_square) in (chess.QUEEN,chess.ROOK,chess.BISHOP)
               and chess.square_distance(m.from_square,m.to_square)>=3]
            if not a:return None
        return encode(b,theme,level,a,{},"Возьми самую ценную фигуру, которую соперник не может сразу отбить."
                      if theme=="hanging" else "Дальним ходом слона, ладьи или ферзя возьми самую ценную доступную фигуру без немедленного ответного взятия.",
                      "Проверь линии и диагонали. После взятия мысленно проверь ответное взятие соперника.",
                      "Это взятие выигрывает фигуру: противник не может сразу взять твою фигуру обратно.")
    if theme=="defense":
        ts=threats(b)
        danger=[sq for sq in {m.to_square for m in ts} if b.piece_type_at(sq) in (chess.QUEEN,chess.ROOK,chess.BISHOP,chess.KNIGHT)]
        if not danger:return None
        sq=max(danger,key=lambda s:VALUES[b.piece_type_at(s)])
        # Only ask about an actual material-loss threat: attacker can take without recapture.
        x=b.copy(stack=False); x.turn=not b.turn; x.ep_square=None
        if not any(m.to_square==sq and capture_safe(x,m) for m in ts):return None
        a=[m for m in legal if m.from_square==sq and capture_safe(b,m)]
        if not a:return None
        return encode(b,theme,level,a,{},f"Спаси фигуру на {chess.square_name(sq)} ({PIECES[b.piece_type_at(sq)]}). Перемести её туда, где её нельзя сразу взять.",
                      f"Посмотри, кто атакует {chess.square_name(sq)}, и проверь новое поле перед ходом.",
                      "На новом поле соперник не может немедленно забрать спасённую фигуру.",focus=chess.square_name(sq))

def random_board(r,theme,level):
    b=chess.Board.empty()
    b.turn=r.choice([chess.WHITE,chess.BLACK])
    side=b.turn
    if theme in ("mate1","mate2"):
        # Edge placement increases chance of a meaningful mating exercise.
        edge=[s for s in chess.SQUARES if chess.square_rank(s) in (0,7) or chess.square_file(s) in (0,7)]
        ek=r.choice(edge)
        wk=r.choice([s for s in chess.SQUARES if 2<=chess.square_distance(s,ek)<=4])
        b.set_piece_at(ek,chess.Piece(chess.KING,not side)); b.set_piece_at(wk,chess.Piece(chess.KING,side))
        pieces=[(side,r.choice([chess.QUEEN,chess.ROOK]))]
        if theme=="mate2" or level==2: pieces.append((side,r.choice([chess.ROOK,chess.QUEEN,chess.BISHOP,chess.KNIGHT])))
        if level==2 and theme=="mate1":pieces.append((not side,chess.PAWN))
    else:
        wk,ek=r.sample(chess.SQUARES,2)
        b.set_piece_at(wk,chess.Piece(chess.KING,side)); b.set_piece_at(ek,chess.Piece(chess.KING,not side))
        if theme=="fork":
            pieces=[(side,chess.KNIGHT),(not side,r.choice([chess.ROOK,chess.QUEEN]))]
        elif theme=="defense":
            pieces=[(side,r.choice([chess.QUEEN,chess.ROOK,chess.BISHOP,chess.KNIGHT])),
                    (not side,r.choice([chess.QUEEN,chess.ROOK,chess.BISHOP,chess.KNIGHT]))]
        else:
            pieces=[(side,r.choice([chess.QUEEN,chess.ROOK,chess.BISHOP] if theme=="lines" else [chess.QUEEN,chess.ROOK,chess.BISHOP,chess.KNIGHT])),
                    (not side,r.choice([chess.KNIGHT,chess.BISHOP,chess.ROOK,chess.QUEEN]))]
        if level==2:pieces.extend([(side,r.choice([chess.PAWN,chess.BISHOP,chess.KNIGHT])),(not side,r.choice([chess.PAWN,chess.BISHOP,chess.KNIGHT]))])
    for color,kind in pieces:
        choices=[s for s in chess.SQUARES if not b.piece_at(s) and (kind!=chess.PAWN or chess.square_rank(s) not in (0,7))]
        b.set_piece_at(r.choice(choices),chess.Piece(kind,color))
    return b

def build_originals():
    rng=random.Random(243956)
    bank=[]
    for theme in THEMES:
        for level in (1,2):
            n=24 if theme=="mate2" else 60
            found=set()
            for _ in range(50000):
                b=random_board(rng,theme,level)
                if not b.is_valid():continue
                key=b.board_fen()+str(b.turn)
                if key in found:continue
                p=original(b,theme,level)
                if p:
                    found.add(key)
                    p["id"]=f"{theme}-{level}-{len(found):03}"
                    bank.append(p)
                    if len(found)==n:break
            if len(found)!=n:raise RuntimeError(f"Only {len(found)} for {theme}/{level}")
    return bank

def read_personal(report):
    result=[]; counts=collections.Counter(); seen=set()
    for item in report.get("analysis",[]):
        f=item.get("findings",{})
        for e in f.get("biggest_errors",[]):
            if e.get("cp_loss",0)<150:continue
            try:
                b=chess.Board(e["fen_before"])
                if not b.is_valid() or b.is_game_over():continue
                best=b.parse_san(e["best"])
                played=b.parse_san(e["played"])
                if best==played or b.fen() in seen:continue
                seen.add(b.fen())
                theme="defense"
                mate=mates(b)
                if mate:theme="mate1"
                elif b.is_capture(best) and capture_safe(b,best):theme="hanging"
                elif best in fork_solutions(b)[0]:theme="fork"
                counts[theme]+=1
                prompt="Найди ход, который рекомендовал Stockfish в твоей партии."
                line={}
                # Store SAN for the best move; the report's deeper line is not used as forced proof.
                p=encode(b,"personal",1,[best],line,prompt,
                         "Проверь шахи, взятия и угрозы. Что может сделать противник после твоего хода?",
                         f"В партии ты сыграл {b.san(played)}. В сохранённом анализе Stockfish предпочёл {b.san(best)}. Другие сильные ходы возможны: это не доказательство единственности.",
                         source=item.get("url",""),move=e.get("move_number"),played=b.san(played),
                         loss=e["cp_loss"],recommended_theme=theme,engine=f.get("engine","Stockfish"))
                p["id"]=f"personal-{len(result)+1}-{e.get('ply',0)}-{item.get('url','').split('/')[-1]}"
                result.append(p)
            except (ValueError,KeyError,TypeError):continue
    result.sort(key=lambda p:p["loss"],reverse=True)
    return result[:30],counts

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--report",type=Path,default=Path("reports/latest.json"))
    parser.add_argument("--output",type=Path,default=Path("site/training.json"))
    args=parser.parse_args()
    report=json.loads(args.report.read_text()) if args.report.exists() else {}
    bank=build_originals()
    personal,counts=read_personal(report)
    focus=counts.most_common(1)[0][0] if counts else "defense"
    payload={"version":1,"themes":THEMES,"puzzles":bank,"personal":personal,
             "daily":{"theme":focus,"report_timestamp":report.get("timestamp_msk"),"sample_errors":sum(counts.values()),"counts":dict(counts),"topics":[focus]+[t for t in ("defense","hanging","fork","mate1","lines") if t!=focus][:2]}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"{len(bank)} original, {len(personal)} personal; focus={focus}; {args.output}")

if __name__=="__main__":main()
