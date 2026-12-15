import { describe, expect, it } from 'vitest'
import type { LineMistake, PuzzleLineVerdict } from '../api.ts'
import { playUci } from '../board/rules.ts'
import {
  isLineComplete,
  type LineEntry,
  lineVerdictText,
  mistakeArrows,
  myMoveCount,
  parseThemes,
  puzzlesHash,
  ratingChange,
  ratingLabel,
  themesPageHash,
} from './puzzle.ts'

describe('ratingLabel', () => {
  it('marks a rating that is still a rough guess', () => {
    const rating = { rating: 1500, deviation: 350, attempts: 0, provisional: true }

    expect(ratingLabel(rating)).toBe('1500?')
    expect(ratingLabel({ ...rating, provisional: false })).toBe('1500')
  })
})

describe('ratingChange', () => {
  it('signs the change', () => {
    expect(ratingChange({ before: 1500, after: 1512, rated: true })).toBe('+12')
    expect(ratingChange({ before: 1500, after: 1492, rated: true })).toBe('−8')
    expect(ratingChange({ before: 1500, after: 1500, rated: true })).toBe('±0')
  })

  it('explains a puzzle that did not count', () => {
    expect(ratingChange({ before: 1500, after: 1500, rated: false })).toBe(
      "Not rated: you'd tried this puzzle before.",
    )
  })

  it('says practice leaves the rating alone, even for a repeat', () => {
    expect(ratingChange({ before: 1500, after: 1500, rated: false }, true)).toBe(
      "Practice: your rating doesn't change.",
    )
  })
})

describe('parseThemes', () => {
  it('reads each theme once and skips blanks', () => {
    expect(parseThemes('fork, pin,,fork')).toEqual(['fork', 'pin'])
  })

  it('reads no themes as rated puzzles', () => {
    expect(parseThemes(null)).toEqual([])
    expect(parseThemes('')).toEqual([])
  })
})

describe('puzzlesHash', () => {
  it('lists the themes after a question mark', () => {
    expect(puzzlesHash(['fork', 'pin'])).toBe('#/puzzles?themes=fork,pin')
    expect(themesPageHash(['fork'])).toBe('#/puzzles/themes?themes=fork')
  })

  it('leaves the question mark out without themes', () => {
    expect(puzzlesHash([])).toBe('#/puzzles')
    expect(themesPageHash([])).toBe('#/puzzles/themes')
  })
})

describe('isLineComplete', () => {
  it('needs all my moves, with the replies between them', () => {
    // Three moves of mine and two replies.
    expect(isLineComplete(4, 3, false)).toBe(false)
    expect(isLineComplete(5, 3, false)).toBe(true)
  })

  it('ends early when the game ends', () => {
    expect(isLineComplete(1, 3, true)).toBe(true)
  })
})

describe('myMoveCount', () => {
  it('counts my moves, which come first', () => {
    expect([0, 1, 2, 3].map(myMoveCount)).toEqual([0, 1, 1, 2])
  })
})

// Lichess puzzle 1HmIy after White's Bxe6+. Black's line is Bxe6+ Nxe6 Qc4+
// Kb1 Nxd2+.
const START = 'r4b1r/2qb1kp1/3pB2p/7n/p2Nn2P/4BP2/KPPQN3/3R3R b - - 0 21'

function entries(line: string[]): LineEntry[] {
  let fen = START
  return line.map((uci) => {
    const move = playUci(fen, uci)
    if (move === null) throw new Error(`${uci} isn't legal`)
    const entry = { san: move.san, fenBefore: fen }
    fen = move.after
    return entry
  })
}

function verdict(
  status: 'solved' | 'failed',
  mistake: LineMistake | null,
  leftAt: number | null = null,
): PuzzleLineVerdict {
  return {
    status,
    reply: null,
    solution: null,
    puzzle: null,
    rating: null,
    mistake,
    left_solution_at: leftAt,
  }
}

describe('lineVerdictText', () => {
  it('says a matching line solved it', () => {
    const line = entries(['d7e6', 'd4e6', 'c7c4', 'a2b1', 'e4d2'])

    expect(lineVerdictText(verdict('solved', null), line)).toBe(
      'Solved. Your whole line matches the puzzle.',
    )
  })

  it('names the reply where Stockfish took over', () => {
    const line = entries(['d7e6', 'a2a1', 'e4d2', 'd4e6', 'd2b3'])

    expect(lineVerdictText(verdict('solved', null, 1), line)).toBe(
      "Solved. 22. Ka1 defends as well as the puzzle's reply, so Stockfish " +
        'checked the rest of your line.',
    )
  })

  it('names the tougher defense I missed', () => {
    const line = entries(['d7e6', 'b2b3'])
    const better = { uci: 'd4e6', san: 'Nxe6' }

    expect(
      lineVerdictText(verdict('failed', { ply: 1, kind: 'defense', better }), line),
    ).toBe('You expected 22. b3, but 22. Nxe6 defends better.')
  })

  it("gives the puzzle's move when mine was wrong", () => {
    const line = entries(['f7e7'])
    const better = { uci: 'd7e6', san: 'Bxe6+' }

    expect(
      lineVerdictText(verdict('failed', { ply: 0, kind: 'move', better }), line),
    ).toBe("The puzzle's move is 21... Bxe6+, not 21... Ke7.")
  })

  it("gives Stockfish's move once the line left the puzzle's", () => {
    const line = entries(['d7e6', 'a2a1', 'c7c5'])
    const better = { uci: 'e4d2', san: 'Nxd2' }
    const mistake: LineMistake = { ply: 2, kind: 'move', better }

    expect(lineVerdictText(verdict('failed', mistake, 1), line)).toBe(
      '22... Qc5 lets the win slip. Stockfish plays 22... Nxd2.',
    )
  })

  it('says giving up leaves it unsolved', () => {
    expect(lineVerdictText(verdict('failed', null), [])).toBe(
      'Not solved. Step through the solution below.',
    )
  })
})

describe('mistakeArrows', () => {
  it('draws my move in red and the better one in green', () => {
    const better = { uci: 'e4d2', san: 'Nxd2' }
    const failed = verdict('failed', { ply: 2, kind: 'move', better }, 1)

    expect(mistakeArrows(failed, ['d7e6', 'a2a1', 'c7c5'])).toEqual([
      { from: 'c7', to: 'c5', color: 'red' },
      { from: 'e4', to: 'd2', color: 'green' },
    ])
  })

  it('draws nothing for a solved line', () => {
    expect(mistakeArrows(verdict('solved', null), ['d7e6'])).toEqual([])
  })
})
