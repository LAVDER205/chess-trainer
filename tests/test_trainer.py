import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import trainer


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.item = {
            'url': 'https://www.chess.com/game/live/123',
            'time_class': 'rapid', 'time_control': '600', 'rated': True,
            'rules': 'chess', 'end_time': 1797200000,
            'white': {'username': 'someone', 'rating': 400},
            'black': {'username': 'LAVDER205', 'rating': 425},
            'pgn': '[Event "Live Chess"]\n[White "someone"]\n[Black "LAVDER205"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1',
        }

    def test_selects_valid_rapid(self):
        parsed = trainer.parse_game(self.item)
        self.assertEqual(parsed['result'], 'win')
        self.assertEqual(parsed['color'], 'black')
        self.assertEqual(parsed['plies'], 4)

    def test_filters_unrated(self):
        self.item['rated'] = False
        self.assertIsNone(trainer.parse_game(self.item))

    def test_filters_other_time_controls(self):
        self.item['time_control'] = '900+10'
        self.assertIsNone(trainer.parse_game(self.item))

    def test_rejects_unfinished(self):
        self.item['pgn'] = self.item['pgn'].replace('0-1', '*')
        self.assertIsNone(trainer.parse_game(self.item))

    def test_no_game_without_player(self):
        self.item['black']['username'] = 'not-player'
        self.assertIsNone(trainer.parse_game(self.item))

    def test_summary_empty(self):
        x = trainer.summary([])
        self.assertEqual(x['games'], 0)
        self.assertIsNone(x['win_rate_pct'])


if __name__ == '__main__':
    unittest.main()
