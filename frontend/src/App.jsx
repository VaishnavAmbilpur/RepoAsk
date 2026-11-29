import React, { useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import HomeView from '@/views/HomeView';
import AnswerView from '@/views/AnswerView';
import { apiClient, isLocalhostInProd } from '@/api/client';

export default function App() {
  const [wakingServer, setWakingServer] = useState(false);
  const showLocalhostBanner = isLocalhostInProd();

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      if (active) setWakingServer(true);
    }, 5000);

    apiClient.healthz(controller.signal)
      .then(() => {
        if (active) setWakingServer(false);
      })
      .catch(() => {})
      .finally(() => clearTimeout(timer));

    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, []);

  return (
    <BrowserRouter>
      <div className="min-h-screen bg-[#0A0A0B] text-[#ECECEE] font-['Inter',system-ui,sans-serif] antialiased flex flex-col selection:bg-[#12261A] selection:text-[#4ADE80]">
        {showLocalhostBanner && (
          <div className="bg-[#7F1D1D] text-[#FEE2E2] text-xs px-4 py-2 text-center font-medium">
            This build has no VITE_BACKEND_URL (it is baked at build time). Set it on Vercel and redeploy.
          </div>
        )}
        {wakingServer && (
          <div className="bg-[#1E293B] text-[#93C5FD] text-xs px-4 py-2 text-center font-medium">
            Waking the free server...
          </div>
        )}
        <Routes>
          {/* Home Route (Screen 1: Paste link & Screen 2: Reading repo) */}
          <Route path="/" element={<HomeView />} />

          {/* Repo Workspace (Screen 3: Thinking & Screen 4: Answer Document) */}
          <Route path="/repo/:repoId" element={<AnswerView />} />
          <Route path="/repo/:repoId/ask" element={<Navigate to=".." relative="path" replace />} />
          <Route path="/repo/:repoId/*" element={<Navigate to=".." relative="path" replace />} />

          {/* Catch-all redirect */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
    </BrowserRouter>
  );
}
