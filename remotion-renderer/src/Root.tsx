import React from 'react';
import { Composition } from 'remotion';
import { FacelessReel, FacelessReelProps } from './FacelessReel';

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="FacelessReel"
      component={FacelessReel}
      width={1080}
      height={1920}
      fps={30}
      durationInFrames={900}
      defaultProps={{
        width: 1080,
        height: 1920,
        fps: 30,
        durationSeconds: 30,
        audioPath: '',
        theme: { bg: ['#0B1020', '#1B2A5A'], accent: '#FFD400', text: '#FFFFFF', font: 'Inter' },
        captionStyle: 'pop_highlight',
        captionYPct: 67,
        cues: [],
        background: { mode: 'ambient_gradient', file: '' },
        handle: '@kilnstudio',
        progressBar: true,
      } satisfies FacelessReelProps}
      calculateMetadata={({ props }) => ({
        durationInFrames: Math.max(30, Math.round((props.durationSeconds || 30) * (props.fps || 30))),
        fps: props.fps || 30,
        width: props.width || 1080,
        height: props.height || 1920,
      })}
    />
  );
};
