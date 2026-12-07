import re

import httpx2

from chess_trainer.chesscom import client

JsonObject = dict[str, object]


def make_profile(username: str) -> JsonObject:
    """A made-up player, shaped like a real /pub/player/{username} response."""
    return {
        "avatar": "https://images.example.com/avatar.png",
        "player_id": 123,
        "@id": f"https://api.chess.com/pub/player/{username}",
        "url": f"https://www.chess.com/member/{username}",
        "name": "Example Player",
        "username": username,
        "followers": 3,
        "country": "https://api.chess.com/pub/country/IN",
        "last_online": 1796000000,
        "joined": 1600000000,
        "status": "basic",
        "is_streamer": False,
        "verified": False,
        "league": "Wood",
        "streaming_platforms": [],
    }


def make_stats(rapid_rating: int = 1432) -> JsonObject:
    """Stats shaped like /pub/player/{username}/stats. No bullet games, on purpose."""
    return {
        "chess_daily": {
            "last": {"rating": 1100, "date": 1790000000, "rd": 150},
            "best": {"rating": 1180, "date": 1700000000, "game": "https://x.test/1"},
            "record": {"win": 4, "loss": 6, "draw": 0, "time_per_move": 9000},
        },
        "chess_rapid": {
            "last": {"rating": rapid_rating, "date": 1795000000, "rd": 45},
            "best": {"rating": 1501, "date": 1780000000, "game": "https://x.test/2"},
            "record": {"win": 120, "loss": 110, "draw": 12},
        },
        "chess_blitz": {
            "last": {"rating": 1210, "date": 1794000000, "rd": 60},
            "record": {"win": 30, "loss": 35, "draw": 2},
        },
        "fide": 0,
        "tactics": {
            "highest": {"rating": 1890, "date": 1650000000},
            "lowest": {"rating": 400, "date": 1600000000},
        },
        "puzzle_rush": {"best": {"total_attempts": 30, "score": 27}},
    }


def make_game(
    uuid: str,
    white: str,
    black: str,
    white_result: str = "win",
    black_result: str = "resigned",
    *,
    time_class: str = "rapid",
    rules: str = "chess",
    end_time: int = 1794242268,
    accuracies: dict[str, float] | None = None,
) -> JsonObject:
    """One game shaped like an entry in /pub/player/{username}/games/{YYYY}/{MM}."""
    pgn = (
        '[Event "Live Chess"]\n[Site "Chess.com"]\n'
        f'[White "{white}"]\n[Black "{black}"]\n[Result "1-0"]\n'
        '[ECO "B07"]\n[TimeControl "600"]\n\n'
        "1. e4 {[%clk 0:09:52.8]} 1... d6 {[%clk 0:09:58.9]} 1-0\n"
    )
    game: JsonObject = {
        "url": f"https://www.chess.com/game/live/{uuid}",
        "pgn": pgn,
        "time_control": "600",
        "end_time": end_time,
        "rated": True,
        "tcn": "mC0K",
        "uuid": uuid,
        "initial_setup": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "fen": "rnbqkbnr/ppp1pppp/3p4/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        "time_class": time_class,
        "rules": rules,
        "white": {"rating": 1450, "result": white_result, "username": white},
        "black": {"rating": 1420, "result": black_result, "username": black},
        "eco": "https://www.chess.com/openings/Pirc-Defense",
    }
    if accuracies is not None:
        game["accuracies"] = accuracies
    return game


class FakeChesscom:
    """Answers PubAPI requests from what tests add, and records each request."""

    def __init__(self) -> None:
        self.players: dict[str, tuple[JsonObject, JsonObject]] = {}
        self.games: dict[str, dict[tuple[int, int], list[JsonObject]]] = {}
        self.requests: list[httpx2.Request] = []

    def add_player(self, username: str, rapid_rating: int = 1432) -> None:
        self.players[username] = (make_profile(username), make_stats(rapid_rating))
        self.games.setdefault(username, {})

    def add_games(
        self, username: str, year: int, month: int, games: list[JsonObject]
    ) -> None:
        self.games[username][(year, month)] = games

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path
        not_found = httpx2.Response(404, json={"code": 0, "message": "Not found."})

        if match := re.fullmatch(r"/pub/player/([^/]+)/games/archives", path):
            months = sorted(self.games.get(match[1], {}))
            base = f"https://api.chess.com/pub/player/{match[1]}/games"
            urls = [f"{base}/{year}/{month:02d}" for year, month in months]
            return httpx2.Response(200, json={"archives": urls})

        if match := re.fullmatch(r"/pub/player/([^/]+)/games/(\d{4})/(\d{2})", path):
            months_games = self.games.get(match[1], {})
            key = (int(match[2]), int(match[3]))
            return httpx2.Response(200, json={"games": months_games.get(key, [])})

        if match := re.fullmatch(r"/pub/player/([^/]+)(/stats)?", path):
            if match[1] not in self.players:
                return not_found
            profile, stats = self.players[match[1]]
            return httpx2.Response(200, json=stats if match[2] else profile)

        return not_found

    def client(self) -> httpx2.Client:
        return client.make_client(transport=httpx2.MockTransport(self.handle))
