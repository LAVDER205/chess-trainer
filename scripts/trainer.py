#!/usr/bin/env python3
"""Chess.com public archive -> cached Stockfish analysis -> inspectable JSON/MD reports.

No tokens, cookies or account credentials are needed. All outputs are derived
from published, finished standard rated rapid 10|0 games only.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import chess
import chess.engine
import chess.pgn

USER = os.getenv('CHESS_USERNAME', 'LAVDER205')
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
REPORTS = ROOT / 'reports'
MOSCOW = ZoneInfo('Europe/Moscow')
API = f'https://api.chess.com/pub/player/{USER.lower()}'
UA = f'ChessTrainingReport/1.0 (Chess.com username: {USER}; GitHub: https://github.com/{USER})'


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open('r', encoding='utf-8') as fh:
        return json.load(fh)


def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(path)


def get_json(url: str, attempts: int = 4) -> dict:
    last = None
    for n in range(attempts):
        try:
            request = urllib.request.Request(url, headers={
                'User-Agent': UA,
                'Accept': 'application/json',
                'Accept-Encoding': 'identity',
            })
            with urllib.request.urlopen(request, timeout=35) as response:
                return json.load(response)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            last = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                break
            if n + 1 < attempts:
                time.sleep(min(2 ** n * 2, 15))
    raise RuntimeError(f'API request failed: {url}: {last}')


def get_archives() -> list[str]:
    response = get_json(f'{API}/games/archives')
    archives = response.get('archives')
    if not isinstance(archives, list):
        raise RuntimeError('No valid archives list; preserving prior data')
    return archives


def parse_game(obj: dict) -> dict | None:
    """Only finished rated standard chess rapid 600-second games."""
    if obj.get('time_class') != 'rapid' or str(obj.get('time_control')) != '600':
        return None
    if obj.get('rated') is not True or obj.get('rules', 'chess') != 'chess':
        return None
    if not obj.get('pgn') or not obj.get('end_time') or not obj.get('url'):
        return None
    colors = ['white', 'black']
    selected = next((c for c in colors if obj.get(c, {}).get('username', '').lower() == USER.lower()), None)
    if selected is None:
        return None
    game = chess.pgn.read_game(io.StringIO(obj['pgn']))
    if game is None or game.errors or game.headers.get('Result', '*') not in ('1-0','0-1','1/2-1/2'):
        return None
    board = game.board()
    count = 0
    for move in game.mainline_moves():
        if move not in board.legal_moves:
            return None
        board.push(move)
        count += 1
    if count == 0:
        return None
    outcome = game.headers.get('Result')
    result = ('win' if (outcome == '1-0' and selected == 'white') or (outcome == '0-1' and selected == 'black')
              else 'draw' if outcome == '1/2-1/2' else 'loss')
    when = datetime.fromtimestamp(int(obj['end_time']), timezone.utc).astimezone(MOSCOW)
    return {
        'id': obj['url'].rstrip('/').split('/')[-1],
        'url': obj['url'],
        'end_time': int(obj['end_time']),
        'date_msk': when.isoformat(),
        'color': selected,
        'opponent': obj['black' if selected == 'white' else 'white'].get('username', ''),
        'rating': obj[selected].get('rating'),
        'opponent_rating': obj['black' if selected == 'white' else 'white'].get('rating'),
        'result': result,
        'opening': game.headers.get('Opening') or obj.get('eco') or 'не указано',
        'eco': game.headers.get('ECO') or '',
        'plies': count,
        'pgn': obj['pgn'],
    }


def score_pov(info: dict, pov: chess.Color) -> int:
    # mate_score is a reporting convention, NOT an exact centipawn evaluation.
    return info['score'].pov(pov).score(mate_score=1500)


def analyze_game(item: dict, engine: chess.engine.SimpleEngine, think: float) -> dict:
    game = chess.pgn.read_game(io.StringIO(item['pgn']))
    assert game is not None
    board = game.board()
    my_color = chess.WHITE if item['color'] == 'white' else chess.BLACK
    mistakes = []
    good_moves = []
    acpl = []
    labels = Counter()
    threat_flags = Counter()
    for ply, move in enumerate(game.mainline_moves(), start=1):
        mine = board.turn == my_color
        before_san = board.san(move)
        # Only evaluate the player's own decisions, not opponent moves.
        if mine:
            fen_before = board.fen()
            before = engine.analyse(board, chess.engine.Limit(time=think))
            best = before.get('pv', [None])[0]
            best_san = board.san(best) if best is not None and best in board.legal_moves else None
            bscore = score_pov(before, my_color)
            in_check = board.is_check()
            captures = board.is_capture(move)
            gives_check = board.gives_check(move)
            best_line = board.variation_san(before.get('pv', [])[:6])
            # Compare the selected move against the engine's best in the same position.
            played = before if move == best else engine.analyse(
                board, chess.engine.Limit(time=think), root_moves=[move])
            played_line = board.variation_san(played.get('pv', [])[:6])
            ascore = score_pov(played, my_color)
        board.push(move)
        if not mine:
            continue
        loss = max(0, bscore - ascore)
        # Mate transitions can produce artificial huge losses; still count as severe.
        acpl.append(loss)
        if loss >= 250:
            label = 'blunder'
        elif loss >= 100:
            label = 'mistake'
        elif loss >= 50:
            label = 'inaccuracy'
        else:
            label = 'ok'
        labels[label] += 1
        if label == 'ok':
            if captures or gives_check:
                good_moves.append({
                    'move_number': (ply + 1) // 2, 'side': item['color'],
                    'played': before_san, 'fen_before': fen_before,
                    'line': played_line, 'score_before_cp': bscore,
                    'score_played_cp': ascore, 'cp_loss': loss,
                    'capture': captures, 'check': gives_check,
                })
            continue
        if in_check:
            threat_flags['while_in_check'] += 1
        if captures:
            threat_flags['capture_decisions'] += 1
        if board.is_check():
            threat_flags['checks_that_lost_eval'] += 1
        mistakes.append({
            'move_number': (ply + 1) // 2,
            'side': item['color'],
            'played': before_san,
            'best': best_san,
            'cp_loss': loss,
            'classification': label,
            'fen_before': fen_before,
            'fen_after': board.fen(),
            'best_line': best_line,
            'played_line': played_line,
            'score_before_cp': bscore,
            'score_played_cp': ascore,
            'ply': ply,
        })
    mistakes.sort(key=lambda x: x['cp_loss'], reverse=True)
    return {
        'engine': engine.id.get('name', 'Stockfish'),
        'engine_time_per_position_s': think,
        'mate_score_mapping_cp': 1500,
        'evaluated_user_moves': len(acpl),
        'mean_centipawn_loss': round(sum(acpl) / len(acpl), 1) if acpl else None,
        'classification_counts': dict(labels),
        'threat_indicators': dict(threat_flags),
        'biggest_errors': mistakes[:8],
        'candidate_good_moves': good_moves[-8:],
        'analyzed_at_utc': datetime.now(timezone.utc).isoformat(),
    }


def summary(games: list[dict]):
    outcomes = Counter(g['result'] for g in games)
    dates = sorted(games, key=lambda x: x['end_time'])
    openings = Counter((g['eco'] or g['opening']) for g in games)
    return {
        'games': len(games),
        'wins': outcomes['win'], 'draws': outcomes['draw'], 'losses': outcomes['loss'],
        'win_rate_pct': round(outcomes['win'] / len(games) * 100, 1) if games else None,
        'earliest': dates[0]['date_msk'] if dates else None,
        'latest': dates[-1]['date_msk'] if dates else None,
        'first_rating': dates[0]['rating'] if dates else None,
        'last_rating': dates[-1]['rating'] if dates else None,
        'openings': [{'name': k, 'games': v} for k, v in openings.most_common(10)],
    }


def user_summary(g: dict, analysis: dict | None) -> str:
    color = 'белые' if g['color'] == 'white' else 'чёрные'
    result = {'win': 'победа', 'loss': 'поражение', 'draw': 'ничья'}[g['result']]
    line = f"- {g['date_msk'][:10]} · {result} · {color} vs {g['opponent']} · [партия]({g['url']})"
    if analysis and analysis.get('biggest_errors'):
        error = analysis['biggest_errors'][0]
        line += f" · ключевой ход: **{error['move_number']}{'...' if g['color']=='black' else '.'}{error['played']}**, вариант движка: {error['best']} (потеря ≈{error['cp_loss']} cp)"
    return line


def build_reports(all_games: dict, analyses: dict, processed: list[str], first_run: bool, new_ids: set[str]):
    now = datetime.now(MOSCOW)
    games = sorted(all_games.values(), key=lambda x: x['end_time'])
    started = now - timedelta(days=1)
    yesterday = [g for g in games if datetime.fromtimestamp(g['end_time'], timezone.utc).astimezone(MOSCOW) >= started]
    week_start = now.date() - timedelta(days=now.weekday())
    week_start_prev = week_start - timedelta(days=7)
    week = [g for g in games if datetime.fromtimestamp(g['end_time'], timezone.utc).astimezone(MOSCOW).date() >= week_start]
    prev_week = [g for g in games if week_start_prev <= datetime.fromtimestamp(g['end_time'], timezone.utc).astimezone(MOSCOW).date() < week_start]
    fresh_processed = [all_games[k] for k in processed if k in all_games]
    recent_analysis = [g for g in fresh_processed if datetime.fromtimestamp(g['end_time'], timezone.utc).astimezone(MOSCOW) >= started]
    new_games = [g for g in games if g['id'] in new_ids]
    # The initial sync is historical; only the last 24h are eligible for its daily report.
    daily_games = yesterday if first_run else new_games
    def condensed(g):
        a = analyses.get(g['id'])
        return dict(url=g['url'], findings=(
            dict(a, biggest_errors=a['biggest_errors'][:3],
                 candidate_good_moves=a.get('candidate_good_moves', [])[-3:]) if a else None))
    
    progress = {'timestamp_msk': now.isoformat(),
                'source': 'Chess.com Published-Data API',
                'first_run': first_run,
                'completed_last_24h': summary(yesterday),
                'analyzed_in_run': len(processed),
                'analyzed_games_last_24h': len(recent_analysis),
                'historical_games_processed_this_run': len(processed) - len(recent_analysis),
                'total_fetched': len(games), 'total_analyzed': len(analyses),
                'backlog': max(0, len(games) - len(analyses)),
                'last_24h_games': [{k: g[k] for k in ('url','date_msk','result','color','opponent','rating','eco')} for g in yesterday],
                'new_since_previous_sync': summary(daily_games),
                'new_games': [{k: g[k] for k in ('url','date_msk','result','color','opponent','rating','eco','opening')} for g in daily_games],
                'analysis': [condensed(g) for g in daily_games]}
    week_report = {'timestamp_msk': now.isoformat(),
                   'week_start_msk': week_start.isoformat(),
                   'current_week': summary(week),
                   'previous_week': summary(prev_week),
                   'current_week_analyzed': sum(g['id'] in analyses for g in week),
                   'current_week_games': [{k:g[k] for k in ('url','date_msk','result','color','opponent','rating','eco')} for g in week],
                   'current_week_key_errors': sorted([dict(url=g['url'], **e) for g in week for e in analyses.get(g['id'],{}).get('biggest_errors',[])[:2]], key=lambda e: e['cp_loss'], reverse=True)[:20],
                   'current_week_move_counts': dict(sum((Counter(analyses.get(g['id'],{}).get('classification_counts',{})) for g in week), Counter())),
                   'previous_week_move_counts': dict(sum((Counter(analyses.get(g['id'],{}).get('classification_counts',{})) for g in prev_week), Counter())),
                   'previous_week_analyzed': sum(g['id'] in analyses for g in prev_week)}
    save_json(REPORTS/'latest.json', progress)
    save_json(REPORTS/'weekly.json', week_report)
    save_json(DATA/'games.json', {k: {field: val for field, val in g.items() if field != 'pgn'} for k, g in all_games.items()})
    save_json(DATA/'analysis.json', analyses)
    lines = [f'# Chess.com · {USER} · {now:%d.%m.%Y %H:%M} МСК', '',
             f"Собрано рейтинговых rapid 10|0 партий: **{len(games)}**, разобрано Stockfish: **{len(analyses)}** (осталось: **{progress['backlog']}**).", '',
             '## Последние 24 часа', '',
             f"Партий: **{len(yesterday)}**; побед: **{summary(yesterday)['wins']}**; поражений: **{summary(yesterday)['losses']}**; ничьих: **{summary(yesterday)['draws']}**.", '']
    lines.extend(user_summary(g, analyses.get(g['id'])) for g in yesterday[-20:])
    if not yesterday:
        lines.append('Новых партий за последние 24 часа нет.')
    lines += ['', '## Разобрано во время текущего запуска', '']
    lines.extend(user_summary(g, analyses.get(g['id'])) for g in fresh_processed[-40:])
    if not fresh_processed:
        lines.append('Новых для анализа партий нет.')
    lines += ['', '## Статистика текущей недели', '',
              f"Партий: **{len(week)}** (предыдущая неделя: **{len(prev_week)}**).",
              f"Победы/ничьи/поражения: **{summary(week)['wins']}/{summary(week)['draws']}/{summary(week)['losses']}**; предыдущая неделя: **{summary(prev_week)['wins']}/{summary(prev_week)['draws']}/{summary(prev_week)['losses']}**.", '',
              '### Ограничения', '',
              'Это статистика полученных завершённых партий. Stockfish анализирует только перечисленные как разобранные игры; малая глубина и лимит времени означают, что оценки приблизительные. Слепые причины ошибок вроде «не заметил пешку» автоматически не определяются — они требуют проверки позиции человеком.']
    (REPORTS/'latest.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--engine', default=os.getenv('STOCKFISH_PATH','/usr/games/stockfish'))
    p.add_argument('--think', type=float, default=float(os.getenv('ENGINE_SECONDS','0.06')))
    p.add_argument('--max-analyze', type=int, default=int(os.getenv('MAX_ANALYZE','40')))
    args = p.parse_args()
    if args.think < 0.01 or args.max_analyze < 1:
        p.error('Positive --think (>= 0.01) and --max-analyze required')
    if not Path(args.engine).exists():
        raise RuntimeError(f'Stockfish missing at {args.engine}; refusing to label games as analyzed')
    DATA.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    old_index = load_json(DATA/'games.json', {})
    old_analysis = load_json(DATA/'analysis.json', {})
    if not isinstance(old_index, dict) or not isinstance(old_analysis, dict):
        raise RuntimeError('Corrupt stored data')
    was_empty = not old_index
    archive_urls = get_archives()
    # Fetch all archives to support retrospective and weekly comparison; serial requests.
    fetched = {}
    for url in archive_urls:
        data = get_json(url)
        if not isinstance(data.get('games'), list):
            raise RuntimeError(f'Invalid games list from {url}; preserving old reports')
        for entry in data['games']:
            item = parse_game(entry)
            if item:
                fetched[item['id']] = item
        time.sleep(0.35)
    if set(old_index) - set(fetched):
        raise RuntimeError('API omitted previously indexed games; preserving old data')
    # Analyze NEWEST games first, then steadily fill historical backlog.
    pending = sorted((g for g in fetched.values() if g['id'] not in old_analysis), key=lambda x: x['end_time'], reverse=True)[:args.max_analyze]
    with chess.engine.SimpleEngine.popen_uci(args.engine) as engine:
        info = engine.id.get('name','Stockfish')
        print(f'Engine: {info}; eligible games: {len(fetched)}; pending this run: {len(pending)}')
        for i, g in enumerate(pending, 1):
            old_analysis[g['id']] = analyze_game(g, engine, args.think)
            print(f"Analyzed {i}/{len(pending)}: {g['url']}", flush=True)
    # All API accesses and analyses completed. Only now overwrite published reports.
    old_analysis = {k: v for k, v in old_analysis.items() if k in fetched}
    build_reports(fetched, old_analysis, [g['id'] for g in pending], was_empty, set(fetched) - set(old_index))
    print(f"Published {len(fetched)} games, {len(old_analysis)} analyses; remaining {len(fetched)-len(old_analysis)}")


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
