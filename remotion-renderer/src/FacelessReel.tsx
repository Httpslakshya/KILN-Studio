import React from 'react';
import { AbsoluteFill, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';

export interface WordTiming {
  w: string;
  start: number;
  end: number;
}

export interface CueItem {
  text: string;
  start: number;
  end: number;
  words?: WordTiming[];
}

export interface FacelessReelProps {
  width: number;
  height: number;
  fps: number;
  durationSeconds: number;
  audioPath: string;
  theme: { bg: string[]; accent: string; text: string; font: string };
  captionStyle: string;
  captionYPct: number;
  cues: CueItem[];
  background: { mode: string; file: string };
  handle: string;
  progressBar: boolean;
}

const BackgroundLayer: React.FC<{ bg: string[]; file: string; progress: number }> = ({ bg, file, progress }) => {
  if (file) {
    return (
      <AbsoluteFill>
        <OffthreadVideo src={file.startsWith('http') ? file : staticFile(file)} muted style={{ width: '100%', height: '100%', objectFit: 'cover', filter: 'brightness(0.84)' }} />
      </AbsoluteFill>
    );
  }
  const c0 = bg[0] || '#0B1020';
  const c1 = bg[1] || '#1B2A5A';
  const shift = Math.round(Math.sin(progress * Math.PI * 2) * 14);
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at ${50 + shift}% 30%, ${c1} 0%, ${c0} 75%)`,
      }}
    />
  );
};

const KineticCaption: React.FC<{ cue: CueItem | undefined; nowSec: number; accent: string; yPct: number }> = ({
  cue,
  nowSec,
  accent,
  yPct,
}) => {
  if (!cue) return null;
  const words = cue.words && cue.words.length ? cue.words : [{ w: cue.text, start: cue.start, end: cue.end }];
  return (
    <div
      style={{
        position: 'absolute',
        left: 90,
        right: 120,
        top: `${yPct}%`,
        transform: 'translateY(-50%)',
        textAlign: 'center',
        fontWeight: 900,
        fontSize: 64,
        lineHeight: 1.15,
        textShadow: '0 6px 24px rgba(0,0,0,0.85)',
        textTransform: 'uppercase',
      }}
    >
      {words.map((item, idx) => {
        const active = nowSec >= item.start && nowSec <= item.end;
        return (
          <span
            key={idx}
            style={{
              display: 'inline-block',
              margin: '0 8px',
              color: active ? accent : '#FFFFFF',
              transform: active ? 'scale(1.08)' : 'scale(1)',
            }}
          >
            {item.w}
          </span>
        );
      })}
    </div>
  );
};

export const FacelessReel: React.FC<FacelessReelProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const nowSec = frame / fps;
  const progress = durationInFrames > 0 ? frame / durationInFrames : 0;
  const activeCue = props.cues.find((c) => nowSec >= c.start && nowSec <= c.end);

  return (
    <AbsoluteFill style={{ fontFamily: props.theme.font || 'Inter, sans-serif', color: props.theme.text || '#FFFFFF' }}>
      <BackgroundLayer bg={props.theme.bg || []} file={props.background?.file || ''} progress={progress} />
      {props.progressBar && (
        <div style={{ position: 'absolute', top: 0, left: 0, height: 10, width: `${Math.round(progress * 100)}%`, background: props.theme.accent || '#FFD400' }} />
      )}
      {props.handle && (
        <div
          style={{
            position: 'absolute',
            top: 230,
            left: '50%',
            transform: 'translateX(-50%)',
            background: 'rgba(17,17,24,0.72)',
            padding: '8px 20px',
            borderRadius: 12,
            fontSize: 28,
            fontWeight: 700,
          }}
        >
          {props.handle}
        </div>
      )}
      <KineticCaption cue={activeCue} nowSec={nowSec} accent={props.theme.accent || '#FFD400'} yPct={props.captionYPct || 67} />
    </AbsoluteFill>
  );
};
