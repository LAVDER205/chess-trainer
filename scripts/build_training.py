"""Generate original, rule-checked chess exercises and a private-to-browser study plan."""
import argparse
import collections
import hashlib
import os
import shlex
import shutil
import json
import random
from pathlib import Path
import chess
import chess.engine

THEMES = {
    "defense": "Защита фигур",
    "hanging": "Взятие без потерь",
    "fork": "Коневые вилки",
    "lines": "Дальние атаки",
    "mate1": "Мат в один ход",
    "mate2": "Мат в два хода",
    "exchange": "Выгодный размен",
    "attack": "Атака на короля",
    "tactics": "Тактический расчёт",
    "best": "Разбор лучшего хода",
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

def victim(b,m):
    return chess.PAWN if b.is_en_passant(m) else b.piece_type_at(m.to_square) if b.is_capture(m) else None

def gain(b,m):
    """Immediate exchange on the destination, allowing legal recaptures.
    A teaching heuristic, not a full evaluation of the position."""
    v=VALUES.get(victim(b,m),0)
    if not v:return 0
    b.push(m)
    replies=[r for r in b.legal_moves if r.to_square==m.to_square and b.is_capture(r)]
    reply=max([0]+[gain(b,r) for r in replies])
    b.pop()
    return v-reply

def material(b,side):
    return sum((len(b.pieces(k,side))-len(b.pieces(k,not side)))*v for k,v in VALUES.items() if k!=chess.KING)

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
    record=dict(theme=theme, level=level, fen=b.fen(),
                legal=[m.uci() for m in b.legal_moves],
                answers=[m.uci() for m in answers],
                answer_san={m.uci():b.san(m) for m in answers},
                lines={k:b.variation_san(v) for k,v in lines.items()},
                prompt=prompt,hint=hint,explanation=explanation,**extra)
    if theme in ("mate2","fork") and level>=3 and not extra.get("personal"):
        continuations={}
        for u,v in lines.items():
            if len(v)<3:continue
            x=b.copy(stack=False); x.push(v[0]); x.push(v[1])
            second=mates(x) if theme=="mate2" else [v[2]]
            if second and all(m in x.legal_moves for m in second):
                continuations[u]={"reply":v[1].uci(),"reply_san":b.variation_san(v[:2]),"fen":x.fen(),
                                  "legal":[m.uci() for m in x.legal_moves],
                                  "answers":[m.uci() for m in second],
                                  "answer_san":{m.uci():x.san(m) for m in second}}
        record["continuations"]=continuations
    return record

def original(b,theme,level):
    if b.is_check() or b.is_game_over():
        return None
    legal=list(b.legal_moves)
    if theme not in ("mate1","mate2") and mates(b):return None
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
        if any(gain(b,m)>value for m in legal if b.is_capture(m)):return None
        a=[m for m in c if VALUES[b.piece_type_at(m.to_square)]==value]
        if theme=="lines":
            a=[m for m in a if b.piece_type_at(m.from_square) in (chess.QUEEN,chess.ROOK,chess.BISHOP)
               and chess.square_distance(m.from_square,m.to_square)>=3]
            if not a:return None
        return encode(b,theme,level,a,{},"Возьми самую ценную фигуру, которую соперник не может сразу отбить."
                      if theme=="hanging" else "Дальним ходом слона, ладьи или ферзя возьми самую ценную доступную фигуру без немедленного ответного взятия.",
                      "Проверь линии и диагонали. После взятия мысленно проверь ответное взятие соперника.",
                      "Это взятие выигрывает фигуру: противник не может сразу взять твою фигуру обратно.")
    if theme=="exchange":
        captures=[m for m in legal if b.is_capture(m)]
        v=max([0]+[gain(b,m) for m in captures])
        if v<2:return None
        a=[m for m in captures if gain(b,m)==v and not capture_safe(b,m)]
        if not a:return None
        return encode(b,theme,level,a,{},"Найди выгодный размен: учитывай ответные взятия.",
                      "Сравни стоимость взятых фигур и представь, чем соперник ответит.",
                      "После возможных ответных взятий этот размен приносит материал.")
    if theme=="defense":
        # Do not train a mechanical retreat while a winning capture is available.
        if any(gain(b,m)>0 for m in legal if b.is_capture(m)):return None
        ts=threats(b)
        danger=[sq for sq in {m.to_square for m in ts} if b.piece_type_at(sq) in (chess.QUEEN,chess.ROOK,chess.BISHOP,chess.KNIGHT)]
        if not danger:return None
        sq=max(danger,key=lambda s:VALUES[b.piece_type_at(s)])
        # Only ask about an actual material-loss threat: attacker can take without recapture.
        x=b.copy(stack=False); x.turn=not b.turn; x.ep_square=None
        if not any(m.to_square==sq and capture_safe(x,m) for m in ts):return None
        a=[m for m in legal if m.from_square==sq and capture_safe(b,m)]
        if not a:return None
        return encode(b,theme,level,a,{},"Найди безопасный ход: сохрани атакованную фигуру." if level<=2 else "Соперник угрожает выиграть материал. Найди сильную защиту.",
                      f"Посмотри, кто атакует {chess.square_name(sq)}, и проверь новое поле перед ходом.",
                      "На новом поле соперник не может немедленно забрать спасённую фигуру.",focus=chess.square_name(sq) if level==1 else None)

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
        if theme=="mate2" or level>=2: pieces.append((side,r.choice([chess.ROOK,chess.QUEEN,chess.BISHOP,chess.KNIGHT])))
        if level>=2 and theme=="mate1":pieces.append((not side,chess.PAWN))
        if level>=3:pieces.extend([(side,chess.PAWN),(not side,chess.PAWN)])
        if level>=4:pieces.extend([(side,chess.KNIGHT),(not side,chess.PAWN)])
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
        if theme=="exchange":
            pieces.extend([(side,r.choice([chess.PAWN,chess.KNIGHT,chess.BISHOP])),(not side,r.choice([chess.PAWN,chess.KNIGHT,chess.BISHOP]))])
        for _ in range({1:0,2:1,3:3,4:5}[level]):
            pieces.extend([(side,r.choice([chess.PAWN,chess.BISHOP,chess.KNIGHT])),(not side,r.choice([chess.PAWN,chess.BISHOP,chess.KNIGHT]))])
    for color,kind in pieces:
        choices=[s for s in chess.SQUARES if not b.piece_at(s) and (kind!=chess.PAWN or chess.square_rank(s) not in (0,7))]
        b.set_piece_at(r.choice(choices),chess.Piece(kind,color))
    return b

def score_text(score):
    if score.is_mate():
        n=score.mate()
        return ("мат за "+str(n)+" ход(а)") if n>0 else ("угроза форсированного мата против тебя за "+str(abs(n))+" ход(а)")
    v=score.score()
    return f"{v/100:+.2f}"

def equivalent(best,other,margin=70):
    if best.is_mate() or other.is_mate():
        return best.is_mate() and other.is_mate() and best.mate()==other.mate()
    return best.score()-other.score()<=margin

def safe_pv(b, pv):
    x=b.copy(stack=False); moves=[]
    for m in pv:
        if m not in x.legal_moves:break
        moves.append(m);x.push(m)
    return moves

def analyze(engine,b,nodes=12000,multipv=6,root_moves=None):
    if not engine:return []
    n=min(multipv,len(root_moves) if root_moves is not None else b.legal_moves.count())
    if not n:return []
    raw=engine.analyse(b,chess.engine.Limit(nodes=nodes),multipv=n,root_moves=root_moves)
    result=[]
    for info in raw:
        pv=safe_pv(b,info.get("pv",[]))
        if pv and "score" in info:result.append((pv[0],info["score"].pov(b.turn),pv))
    return sorted(result,key=lambda x:x[1],reverse=True)

def concrete(b,pv):
    x=b.copy(stack=False);side=b.turn;before=material(x,side);events=[]
    for i,m in enumerate(pv[:6]):
        san=x.san(m); v=victim(x,m)
        if v is not None:
            who="ты" if x.turn==side else "соперник"
            events.append(f"{who}: {san} — взятие ({PIECES[v]})")
        x.push(m)
        if x.is_checkmate():
            return ("В этом варианте поставлен мат." if x.turn!=side else "В этом варианте соперник ставит мат.")
    delta=material(x,side)-before
    detail="; ".join(events[:3])
    if delta:detail+=f". Изменение материального баланса в показанном отрезке: {delta:+d} пешек"
    return detail+"." if detail else ""

def specific_move(b,m):
    piece=b.piece_type_at(m.from_square); target=victim(b,m)
    facts=[]
    if target:facts.append(f"Ход берёт фигуру: {PIECES[target]} на {chess.square_name(m.to_square)}")
    if b.is_castling(m):facts.append("Ход рокирует короля и подключает ладью")
    if b.is_check():facts.append("Ход отвечает на шах")
    elif b.gives_check(m):facts.append("Ход даёт шах, поэтому соперник обязан реагировать")
    if piece in (chess.KNIGHT,chess.BISHOP) and chess.square_rank(m.from_square)==(0 if b.turn else 7):
        facts.append("Фигура выходит с начальной горизонтали")
    if not b.is_check() and any(r.to_square==m.from_square for r in threats(b)) and capture_safe(b,m):
        facts.append("Атакованная фигура переходит на поле без немедленного ответного взятия")
    return ". ".join(facts)+("." if facts else "")

def grade_original(b,p,engine):
    if p["theme"] in ("mate1","mate2"):return p
    if not engine:return p
    ranked=analyze(engine,b,12000,7)
    if not ranked:return None
    top=ranked[0][1]
    near=[i for i in ranked if equivalent(top,i[1])]
    motif=[i for i in near if i[0].uci() in p["answers"]]
    if not motif:return None
    # Admit equally strong alternatives, even if they solve the situation differently.
    ordered=motif+[i for i in near if i not in motif]
    original_answers=set(p["answers"])
    p["answers"]=[i[0].uci() for i in ordered]
    p["answer_san"]={m.uci():b.san(m) for m,_,_ in ordered}
    p["lines"]={m.uci():p["lines"].get(m.uci(),b.variation_san(pv[:6])) for m,_,pv in ordered}
    p["explanations"]={}
    for m,score,pv in ordered:
        u=m.uci()
        reason=p["explanation"] if u in original_answers else "Этот ход — также сильное проверенное решение, хотя использует другой приём."
        p["explanations"][u]=reason+" "+concrete(b,pv)+f" Оценка движка: {score_text(score)}."
    p["engine_checked"]=True
    if "continuations" in p:p["continuations"]={k:v for k,v in p["continuations"].items() if k in p["answers"]}
    return p

def stable_id(b,theme):
    return theme+"-"+hashlib.sha256((b.fen()+"|"+theme).encode()).hexdigest()[:16]

def build_originals(engine=None,small=False):
    rng=random.Random(243956)
    bank=[]
    for theme in THEMES:
        if theme in ("best","attack","tactics"):continue
        for level in (1,2,3,4):
            n=3 if small else (16 if theme=="mate2" else 30)
            found=set()
            # Complex puzzles use more pieces and require considering more replies.
            for _ in range(60000):
                b=random_board(rng,theme,level)
                if not b.is_valid():continue
                key=b.board_fen()+str(b.turn)
                if key in found:continue
                p=original(b,theme,level)
                if not p:continue
                p=grade_original(b,p,engine)
                if not p:continue
                found.add(key)
                p["id"]=stable_id(b,theme)
                if not any(prev["id"]==p["id"] for prev in bank):
                    bank.append(p)
                if len(found)==n:break
            if len(found)<n:
                print(f"Warning: only {len(found)} for {theme}/{level}",flush=True)
                if not found:raise RuntimeError(f"No tasks for {theme}/{level}")
            if not small:print(f"{theme}/{level}: {len(found)}",flush=True)
    return bank

def classify(b,best,played,pv,played_pv,score,played_score):
    if best in mates(b):return "mate1"
    if score.is_mate() and score.mate()==2:return "mate2"
    if best in fork_solutions(b)[0]:return "fork"
    if b.is_capture(best) and gain(b,best)>=2:
        if not capture_safe(b,best):return "exchange"
        if b.piece_type_at(best.from_square) in (chess.BISHOP,chess.ROOK,chess.QUEEN) and chess.square_distance(best.from_square,best.to_square)>=3:return "lines"
        return "hanging"
    if b.is_check():return "defense"
    if score.is_mate() and score.mate()>0:return "attack"
    if played_score.is_mate() and played_score.mate()<0 and (not score.is_mate() or score.mate()>0):return "defense"
    # A concrete consequence of the actual mistake: an immediately profitable enemy capture.
    if len(played_pv)>=2:
        x=b.copy(stack=False);x.push(played)
        r=played_pv[1]
        if r in x.legal_moves and x.is_capture(r) and gain(x,r)>=2:return "defense"
        if x.is_checkmate():return "best"
    # Classify only concrete consequences in the checked principal variation.
    x=b.copy(stack=False);initial=material(x,b.turn)
    for m in pv[:5]:x.push(m)
    if material(x,b.turn)-initial>=2:return "tactics"
    if b.gives_check(best) and score.score(mate_score=15000)>=200:return "attack"
    return "best"

PROMPTS={
    "mate1":("Поставь мат в один ход.","Перебери все шахи и поля отступления короля."),
    "mate2":("Найди первый ход мата в два хода.","После любого ответа должен быть мат."),
    "fork":("Найди коневую вилку с шахом.","Ищи поле, с которого конь угрожает королю и тяжёлой фигуре."),
    "exchange":("Найди выгодный размен.","Посчитай стоимость фигур после ответных взятий."),
    "lines":("Найди выгодное дальнее взятие.","Проверь открытые линии и диагонали."),
    "hanging":("Найди ход, выигрывающий материал.","Проверь взятия, которые соперник не может выгодно отбить."),
    "defense":("Найди сильный ход, предотвращающий потерю материала или отвечающий на шах.","Что соперник может взять или каким шахом угрожает?"),
    "attack":("Найди сильный ход для атаки на короля.","Рассмотри шахи, угрозы мата и поля отступления."),
    "tactics":("Найди тактический ход, выигрывающий материал в продолжении.","Просчитай ответ соперника и следующее взятие."),
    "best":("Найди сильный ход в критической позиции.","Проверь шахи, взятия, угрозы и ответ соперника."),
}

def read_personal(report,archive=None,engine=None,limit=140):
    result=[]; counts=collections.Counter(); seen=set()
    latest=report.get("analysis",[])
    items=latest+[{"url":f"https://www.chess.com/game/live/{gid}","findings":f}
                  for gid,f in sorted((archive or {}).items(),key=lambda i:i[1].get("analyzed_at_utc",""),reverse=True)]
    latest_ids={i.get("url") for i in latest}
    for item in items:
        f=item.get("findings",{})
        for e in f.get("biggest_errors",[]):
            if len(result)>=limit:break
            if e.get("cp_loss",0)<150:continue
            try:
                b=chess.Board(e["fen_before"])
                if not b.is_valid() or b.is_game_over():continue
                stored_best=b.parse_san(e["best"]);played=b.parse_san(e["played"])
                if stored_best==played or b.fen() in seen:continue
                seen.add(b.fen())
                if not engine:continue  # no unverified 'best move' exercises
                ranked=analyze(engine,b,28000,5)
                if not ranked:continue
                best,score,pv=ranked[0]
                if best==played:continue
                played_eval=next((x for x in ranked if x[0]==played),None)
                if not played_eval:
                    pe=analyze(engine,b,12000,1,[played])
                    if not pe:continue
                    played_eval=pe[0]
                if equivalent(score,played_eval[1],100):continue
                if score<played_eval[1]:continue
                theme=classify(b,best,played,pv,played_eval[2],score,played_eval[1])
                if theme=="best" and not (specific_move(b,best) or concrete(b,pv) or concrete(b,played_eval[2])):
                    continue
                accepted=[x for x in ranked if equivalent(score,x[1])]
                prompt,hint=PROMPTS[theme]
                lines={m.uci():v[:6] for m,_,v in accepted}
                explanation={}
                actual=b.variation_san(played_eval[2][:6])
                why_bad=concrete(b,played_eval[2])
                for m,sc,v in accepted:
                    reason=(specific_move(b,m)+" "+concrete(b,v)).strip()
                    if sc.is_mate() and sc.mate()>0:reason+=f" Движок нашёл форсированный мат за {sc.mate()} ход(а); ниже показано начало варианта."
                    explanation[m.uci()]=(
                        f"{b.san(m)} — проверенный сильный ход. {reason} "
                        f"В партии было {b.san(played)}; пример ответа: {actual}. {why_bad} "
                        f"Сравнение оценок со стороны игрока: {score_text(sc)} против {score_text(played_eval[1])} "
                        f"(приблизительная оценка Stockfish, не официальный рейтинг хода)."
                    )
                    if not reason and not why_bad:explanation[m.uci()]+=" Сравни активность фигур и возможности после обоих показанных вариантов: точную позиционную причину движок не формулирует."
                p=encode(b,theme,3 if len(b.piece_map())<=20 or theme in ("hanging","mate1") else 4,
                         [m for m,_,_ in accepted],lines,prompt,hint,explanation[best.uci()],
                         source=item.get("url",""),move=e.get("move_number"),played=b.san(played),
                         loss=e["cp_loss"],recommended_theme=theme,engine=engine.id.get("name","Stockfish"),
                         explanations=explanation,engine_checked=True,personal=True,actual_line=actual)
                p["id"]="personal-"+stable_id(b,theme)
                result.append(p)
                if item.get("url") in latest_ids:counts[theme]+=1
            except (ValueError,KeyError,TypeError):continue
        if len(result)>=limit:break
    return result,counts

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--report",type=Path,default=Path("reports/latest.json"))
    parser.add_argument("--archive",type=Path,default=Path("data/analysis.json"))
    parser.add_argument("--output",type=Path,default=Path("site/training.json"))
    parser.add_argument("--engine",default=os.getenv("STOCKFISH_PATH") or shutil.which("stockfish") or "/usr/games/stockfish")
    parser.add_argument("--small",action="store_true",help="Small bank for integration tests")
    args=parser.parse_args()
    report=json.loads(args.report.read_text()) if args.report.exists() else {}
    archive=json.loads(args.archive.read_text()) if args.archive.exists() else {}
    # Deployment must not silently publish an unvalidated bank.
    with chess.engine.SimpleEngine.popen_uci(shlex.split(args.engine)) as engine:
        engine.configure({"Hash":32})
        bank=build_originals(engine,args.small)
        personal,counts=read_personal(report,archive,engine,limit=12 if args.small else 140)
        engine_name=engine.id.get("name","Stockfish")
    practical={k:v for k,v in counts.items() if k not in ("best","tactics","attack")}
    focus=max(practical,key=practical.get) if practical else "defense"
    payload={"version":2,"themes":THEMES,"puzzles":bank,"personal":personal,"engine":engine_name,
             "daily":{"theme":focus,"report_timestamp":report.get("timestamp_msk"),"sample_errors":sum(counts.values()),"counts":dict(counts),"topics":[focus]+[t for t in ("defense","hanging","fork","mate1","lines") if t!=focus][:2]}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"{len(bank)} original, {len(personal)} personal; focus={focus}; {args.output}")

if __name__=="__main__":main()
