// Lichess's puzzle themes, grouped for the theme picker. The ids are the
// names in data/puzzles.db. Lichess's "equality" is left out, since only one
// puzzle has it.

export type Theme = { id: string; name: string; description: string }

export type ThemeGroup = { title: string; themes: Theme[] }

export const THEME_GROUPS: ThemeGroup[] = [
  {
    title: 'Tactics',
    themes: [
      {
        id: 'fork',
        name: 'Fork',
        description: "One piece attacks two or more of the opponent's pieces at once.",
      },
      {
        id: 'pin',
        name: 'Pin',
        description:
          "A piece can't move without exposing a more valuable one behind it.",
      },
      {
        id: 'skewer',
        name: 'Skewer',
        description:
          'A valuable piece is attacked and moves away, so the one behind it falls.',
      },
      {
        id: 'discoveredAttack',
        name: 'Discovered attack',
        description: 'Moving one piece opens a line for the piece behind it to attack.',
      },
      {
        id: 'discoveredCheck',
        name: 'Discovered check',
        description:
          'Moving one piece uncovers a check from another, which is then free to act.',
      },
      {
        id: 'doubleCheck',
        name: 'Double check',
        description: 'Two pieces give check at once, so the king has to move.',
      },
      {
        id: 'deflection',
        name: 'Deflection',
        description: 'Pull a defender away from a square or piece it has to guard.',
      },
      {
        id: 'attraction',
        name: 'Attraction',
        description:
          'Force a piece, often the king, onto a square where a tactic works.',
      },
      {
        id: 'clearance',
        name: 'Clearance',
        description:
          'Move a piece out of the way to free a square or line for another.',
      },
      {
        id: 'interference',
        name: 'Interference',
        description:
          'Put a piece on the line between two enemy pieces to cut them apart.',
      },
      {
        id: 'intermezzo',
        name: 'Intermezzo',
        description:
          'Before the expected move, play a threat that has to be answered first.',
      },
      {
        id: 'xRayAttack',
        name: 'X-ray attack',
        description: 'A piece attacks or defends a square through an enemy piece.',
      },
      {
        id: 'capturingDefender',
        name: 'Capture the defender',
        description:
          'Take the piece that guards another, then win the one left unguarded.',
      },
      {
        id: 'hangingPiece',
        name: 'Hanging piece',
        description:
          'An enemy piece is undefended, or not defended enough, and can be taken.',
      },
      {
        id: 'trappedPiece',
        name: 'Trapped piece',
        description: 'A piece has no safe square left and will be lost.',
      },
      {
        id: 'sacrifice',
        name: 'Sacrifice',
        description: 'Give up material for a forced line that gains more back.',
      },
      {
        id: 'quietMove',
        name: 'Quiet move',
        description:
          "No check, capture or threat, but it sets up one that can't be stopped.",
      },
      {
        id: 'defensiveMove',
        name: 'Defensive move',
        description:
          'Find the precise move that avoids losing material or your advantage.',
      },
      {
        id: 'zugzwang',
        name: 'Zugzwang',
        description:
          'The opponent has to move, and every move makes their position worse.',
      },
      {
        id: 'collinearMove',
        name: 'Collinear move',
        description:
          'Two pieces face each other on a line; one moves along it without taking.',
      },
    ],
  },
  {
    title: 'Attacks',
    themes: [
      {
        id: 'kingsideAttack',
        name: 'Kingside attack',
        description: 'Attack the king after it castled on the kingside.',
      },
      {
        id: 'queensideAttack',
        name: 'Queenside attack',
        description: 'Attack the king after it castled on the queenside.',
      },
      {
        id: 'exposedKing',
        name: 'Exposed king',
        description: 'Go after a king with few defenders around it.',
      },
      {
        id: 'attackingF2F7',
        name: 'Attacking f2 or f7',
        description: 'Hit the weak f2 or f7 pawn, as in the Fried Liver Attack.',
      },
    ],
  },
  {
    title: 'Pawns and special moves',
    themes: [
      {
        id: 'advancedPawn',
        name: 'Advanced pawn',
        description: "A pawn deep in the opponent's half, often close to promoting.",
      },
      {
        id: 'promotion',
        name: 'Promotion',
        description: 'The solution promotes a pawn.',
      },
      {
        id: 'underPromotion',
        name: 'Underpromotion',
        description: 'Promote to a knight, bishop or rook instead of a queen.',
      },
      {
        id: 'enPassant',
        name: 'En passant',
        description: 'Take a pawn that has just moved two squares past one of yours.',
      },
      {
        id: 'castling',
        name: 'Castling',
        description: 'Castle to get the king safe and bring a rook into play.',
      },
    ],
  },
  {
    title: 'Checkmate',
    themes: [
      { id: 'mate', name: 'Any mate', description: 'The puzzle ends in checkmate.' },
      { id: 'mateIn1', name: 'Mate in 1', description: 'Checkmate in one move.' },
      { id: 'mateIn2', name: 'Mate in 2', description: 'Checkmate in two moves.' },
      { id: 'mateIn3', name: 'Mate in 3', description: 'Checkmate in three moves.' },
      { id: 'mateIn4', name: 'Mate in 4', description: 'Checkmate in four moves.' },
      {
        id: 'mateIn5',
        name: 'Mate in 5 or more',
        description: 'A long mating line of five moves or more.',
      },
    ],
  },
  {
    title: 'Mating patterns',
    themes: [
      {
        id: 'backRankMate',
        name: 'Back rank mate',
        description: 'Mate on the back rank, where its own pieces keep the king in.',
      },
      {
        id: 'smotheredMate',
        name: 'Smothered mate',
        description: 'A knight mates a king boxed in by its own pieces.',
      },
      {
        id: 'anastasiaMate',
        name: "Anastasia's mate",
        description:
          'A knight and rook or queen trap the king on the edge, by one of its pieces.',
      },
      {
        id: 'arabianMate',
        name: 'Arabian mate',
        description: 'A knight and a rook trap the king in a corner.',
      },
      {
        id: 'bodenMate',
        name: "Boden's mate",
        description:
          'Two bishops on crossing diagonals mate a king hemmed in by its own pieces.',
      },
      {
        id: 'doubleBishopMate',
        name: 'Double bishop mate',
        description:
          'Two bishops on adjacent diagonals mate a king boxed in by its own pieces.',
      },
      {
        id: 'dovetailMate',
        name: 'Dovetail mate',
        description:
          'A queen mates from beside the king, whose own pieces block its escape.',
      },
      {
        id: 'epauletteMate',
        name: 'Epaulette mate',
        description:
          'Pieces on both sides of the checked king take its escape squares.',
      },
      {
        id: 'hookMate',
        name: 'Hook mate',
        description:
          'A rook, knight and pawn mate, with one of its own pawns blocking the king.',
      },
      {
        id: 'operaMate',
        name: 'Opera mate',
        description: 'A rook mates the king, guarded by a bishop.',
      },
      {
        id: 'pillsburysMate',
        name: "Pillsbury's mate",
        description: "A rook mates while a bishop cuts off the king's escape.",
      },
      {
        id: 'morphysMate',
        name: "Morphy's mate",
        description: "A bishop mates while a rook cuts off the king's escape.",
      },
      {
        id: 'cornerMate',
        name: 'Corner mate',
        description: 'A rook or queen holds the king in the corner and a knight mates.',
      },
      {
        id: 'triangleMate',
        name: 'Triangle mate',
        description:
          'A queen and a rook, each a square from the king, form a mating triangle.',
      },
      {
        id: 'killBoxMate',
        name: 'Kill box mate',
        description:
          'A rook beside the king, backed by a queen, mates it inside a 3×3 box.',
      },
      {
        id: 'blindSwineMate',
        name: 'Blind swine mate',
        description: 'Two rooks mate the king inside a 2×2 area.',
      },
      {
        id: 'balestraMate',
        name: 'Balestra mate',
        description: 'A bishop mates while a queen covers the other escape squares.',
      },
      {
        id: 'vukovicMate',
        name: 'Vuković mate',
        description: 'A rook mates with support, while a knight covers escape squares.',
      },
      {
        id: 'swallowstailMate',
        name: "Swallow's tail mate",
        description: "A mate whose pieces form a V shape, like a swallow's tail.",
      },
    ],
  },
  {
    title: 'Endgames',
    themes: [
      {
        id: 'pawnEndgame',
        name: 'Pawn endgame',
        description: 'Only kings and pawns are left.',
      },
      {
        id: 'rookEndgame',
        name: 'Rook endgame',
        description: 'Only rooks and pawns are left.',
      },
      {
        id: 'bishopEndgame',
        name: 'Bishop endgame',
        description: 'Only bishops and pawns are left.',
      },
      {
        id: 'knightEndgame',
        name: 'Knight endgame',
        description: 'Only knights and pawns are left.',
      },
      {
        id: 'queenEndgame',
        name: 'Queen endgame',
        description: 'Only queens and pawns are left.',
      },
      {
        id: 'queenRookEndgame',
        name: 'Queen and rook endgame',
        description: 'Only queens, rooks and pawns are left.',
      },
    ],
  },
  {
    title: 'Phase',
    themes: [
      { id: 'opening', name: 'Opening', description: 'A tactic in the opening.' },
      {
        id: 'middlegame',
        name: 'Middlegame',
        description: 'A tactic in the middlegame.',
      },
      { id: 'endgame', name: 'Endgame', description: 'A tactic in the endgame.' },
    ],
  },
  {
    title: 'Length',
    themes: [
      { id: 'oneMove', name: 'One move', description: 'Only one move to find.' },
      { id: 'short', name: 'Short', description: 'Two moves to find.' },
      { id: 'long', name: 'Long', description: 'Three moves to find.' },
      { id: 'veryLong', name: 'Very long', description: 'Four moves or more to find.' },
    ],
  },
  {
    title: 'Goal',
    themes: [
      {
        id: 'advantage',
        name: 'Advantage',
        description: 'Win a clear advantage, worth 2 to 6 pawns to Stockfish.',
      },
      {
        id: 'crushing',
        name: 'Crushing',
        description: 'Punish a blunder for an advantage worth more than 6 pawns.',
      },
    ],
  },
  {
    title: 'Source',
    themes: [
      {
        id: 'master',
        name: 'Master games',
        description: 'From games by titled players.',
      },
      {
        id: 'masterVsMaster',
        name: 'Master vs master',
        description: 'From games between two titled players.',
      },
      {
        id: 'superGM',
        name: 'Super GM games',
        description: "From games by the world's best players.",
      },
    ],
  },
]

const THEMES_BY_ID = new Map(
  THEME_GROUPS.flatMap((group) => group.themes).map((theme) => [theme.id, theme]),
)

export function findTheme(id: string): Theme | undefined {
  return THEMES_BY_ID.get(id)
}

// A theme's name, such as "X-ray attack". A theme Lichess adds later gets its
// camel case split instead: "mateIn6" becomes "Mate in 6".
export function themeName(id: string): string {
  const theme = findTheme(id)
  if (theme) return theme.name
  const words = id.replace(/([a-z])([A-Z0-9])/g, '$1 $2').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}
