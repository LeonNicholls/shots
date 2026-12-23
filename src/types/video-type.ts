export enum VideoType {
  MOVIE = 'movie',
  MICRO_DRAMA = 'micro-drama',
}

export function parseVideoType(value: string): VideoType {
  if (value === 'micro-drama') return VideoType.MICRO_DRAMA;
  if (value === 'movie') return VideoType.MOVIE;
  throw new Error(`Invalid video type: "${value}". Must be "movie" or "micro-drama".`);
}
