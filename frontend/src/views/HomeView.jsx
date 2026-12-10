import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  BookOpen,
  Sparkles,
  ArrowRight,
  FolderGit2,
  CheckCircle2,
  Github,
  Layers,
  Loader2,
} from 'lucide-react';
import { apiClient } from '@/api/client';

const SAMPLE_REPOS = [
  { name: 'pallets/flask', url: 'https://github.com/pallets/flask' },
  { name: 'expressjs/express', url: 'https://github.com/expressjs/express' },
  { name: 'fastapi/fastapi', url: 'https://github.com/fastapi/fastapi' },
];

export default function HomeView() {
  const [url, setUrl] = useState('');
  const [isGenerating, setIsGenerating] = useState(false);
  const [repoDisplayName, setRepoDisplayName] = useState('');
  const [taskStatus, setTaskStatus] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');
  const [recentRepos, setRecentRepos] = useState([]);
  const [wikiProjects, setWikiProjects] = useState([]);

  const navigate = useNavigate();
  const stopStreamRef = useRef(null);

  useEffect(() => {
    apiClient.listRepos()
      .then((data) => {
        if (data?.repositories) setRecentRepos(data.repositories);
      })
      .catch(() => {});

    apiClient.listProcessedProjects()
      .then((projects) => {
        if (Array.isArray(projects)) setWikiProjects(projects);
      })
      .catch(() => {});

    return () => {
      stopStreamRef.current?.();
    };
  }, []);

  const wikiSet = new Set(wikiProjects.map((p) => `${p.owner}/${p.repo}`.toLowerCase()));

  const handleGenerateWiki = async (targetUrl) => {
    const rawUrl = (targetUrl || url).trim();
    if (!rawUrl) return;

    setErrorMessage('');
    const match = rawUrl.match(/(?:https?:\/\/)?(?:www\.)?github\.com\/([^/\s?#]+)\/([^/\s?#]+)/i);
    const repoName = match ? `${match[1]}/${match[2].replace(/\.git$/, '')}` : rawUrl;

    setRepoDisplayName(repoName);
    setIsGenerating(true);
    setTaskStatus({ status: 'queued', pages_done: 0, pages_total: 0, current_page_ids: [] });

    try {
      const submitted = await apiClient.submitWikiTask(rawUrl);
      stopStreamRef.current?.();
      stopStreamRef.current = apiClient.streamWikiTask(submitted.task_id, {
        onProgress: (st) => {
          setTaskStatus(st);
        },
        onDone: async (st) => {
          setTaskStatus(st);
          try {
            const idx = await apiClient.repoIndexStatus(rawUrl);
            if (idx?.repo_id) {
              navigate(`/repo/${idx.repo_id}`);
              return;
            }
          } catch (_) {}
          const list = await apiClient.listRepos().catch(() => null);
          const found = list?.repositories?.find((r) => `${r.owner}/${r.name}`.toLowerCase() === repoName.toLowerCase());
          if (found) {
            navigate(`/repo/${found.id}`);
          } else {
            setIsGenerating(false);
          }
        },
        onError: (err) => {
          setIsGenerating(false);
          setErrorMessage(err?.message || 'Wiki generation failed.');
        },
      });
    } catch (err) {
      setIsGenerating(false);
      const parts = [err.message || 'Failed to start wiki generation.'];
      if (err.hint) parts.push(err.hint);
      if (err.requestId) parts.push(`ref: ${err.requestId}`);
      setErrorMessage(parts.join(' — '));
    }
  };

  const handleQuickIndex = async (targetUrl) => {
    const rawUrl = (targetUrl || url).trim();
    if (!rawUrl) return;
    setErrorMessage('');
    setIsGenerating(true);
    setRepoDisplayName(rawUrl);
    setTaskStatus({ status: 'indexing', pages_done: 0, pages_total: 0, current_page_ids: [] });
    try {
      const res = await apiClient.indexRepo(rawUrl);
      navigate(`/repo/${res.data.repo_id}`);
    } catch (err) {
      setIsGenerating(false);
      setErrorMessage(err.message || 'Failed to index repository.');
    }
  };

  const handleCancel = () => {
    stopStreamRef.current?.();
    setIsGenerating(false);
    setTaskStatus(null);
  };

  if (isGenerating) {
    const done = taskStatus?.pages_done || 0;
    const total = taskStatus?.pages_total || 0;
    const pct = total > 0 ? Math.min(95, Math.round((done / total) * 100)) : 20;

    return (
      <div className="min-h-screen flex flex-col bg-[#0A0A0B] text-[#ECECEE]">
        <header className="h-[68px] flex items-center justify-between px-6 sm:px-8 border-b border-[#232328] bg-[#0D0D10]">
          <div className="flex items-center gap-3">
            <BookOpen className="w-5 h-5 text-[#4ADE80]" />
            <span className="font-bold text-lg tracking-tight">RepoAsk</span>
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-[#131316] border border-[#2A2A30] text-[#A1A1AA]">
              {repoDisplayName}
            </span>
          </div>
          <button
            onClick={handleCancel}
            className="px-3.5 py-1.5 rounded-lg text-xs font-medium text-[#D4D4DA] hover:text-white bg-[#141418] hover:bg-[#1E1E24] border border-[#27272F] cursor-pointer"
          >
            Cancel
          </button>
        </header>

        <main className="flex-1 flex items-center justify-center p-6">
          <div className="w-full max-w-[560px] p-7 bg-[#0D0D10] border border-[#232328] rounded-2xl shadow-2xl space-y-5">
            <div className="flex items-center gap-3">
              <Loader2 className="w-5 h-5 text-[#4ADE80] animate-spin" />
              <div>
                <h1 className="text-xl font-bold text-[#ECECEE]">Generating Wiki for {repoDisplayName}</h1>
                <p className="text-xs text-[#A1A1AA] mt-0.5">
                  LangGraph pipeline: ingest → plan_wiki → parallel generate_page → save_cache
                </p>
              </div>
            </div>

            <div className="w-full h-2 bg-[#18181B] rounded-full overflow-hidden">
              <div
                className="h-full bg-[#4ADE80] transition-all duration-500"
                style={{ width: `${pct}%` }}
              />
            </div>

            <div className="flex items-center justify-between text-xs text-[#A1A1AA]">
              <span className="capitalize">Status: {taskStatus?.status || 'queued'}</span>
              <span>{total > 0 ? `${done} / ${total} pages` : 'Planning outline...'}</span>
            </div>

            {taskStatus?.current_page_ids?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {taskStatus.current_page_ids.map((pid) => (
                  <span key={pid} className="text-[11px] px-2.5 py-0.5 rounded-md bg-[#12261A] text-[#4ADE80] border border-[#1E3A2A]">
                    Writing: {pid}
                  </span>
                ))}
              </div>
            )}
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#0A0A0B] text-[#ECECEE]">
      {/* DeepWiki-style Header */}
      <header className="h-[68px] flex items-center justify-between px-6 sm:px-10 border-b border-[#1E1E24] bg-[#0D0D10]/80 backdrop-blur">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-[#12261A] border border-[#1E3A2A] flex items-center justify-center">
            <BookOpen className="w-4 h-4 text-[#4ADE80]" />
          </div>
          <span className="font-bold text-lg tracking-tight">RepoAsk</span>
          <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-[#18181B] border border-[#27272A] text-[#A1A1AA]">
            DeepWiki UI
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs text-[#A1A1AA]">
          <span>{wikiProjects.length} Wikis</span>
          <span>·</span>
          <span>{recentRepos.length} Repos Indexed</span>
        </div>
      </header>

      {/* Hero Section */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-6 py-14 flex flex-col gap-12">
        <section className="text-center max-w-2xl mx-auto space-y-5">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#131316] border border-[#27272F] text-xs text-[#A1A1AA]">
            <Sparkles className="w-3.5 h-3.5 text-[#4ADE80]" />
            <span>LangGraph Wiki Generation + 7-Node Cited Q&amp;A</span>
          </div>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-[#FAFAFA]">
            Which repo would you like to understand?
          </h1>
          <p className="text-sm sm:text-base text-[#A1A1AA]">
            Paste any public GitHub repository URL to generate a structured multi-page wiki with Mermaid diagrams and verified file-and-line citations.
          </p>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleGenerateWiki();
            }}
            className="mt-6 flex flex-col sm:flex-row gap-2.5"
          >
            <div className="flex-1 relative">
              <Github className="w-4 h-4 text-[#71717A] absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://github.com/owner/repository"
                className="w-full h-12 pl-10 pr-4 rounded-xl bg-[#121215] border border-[#27272F] text-sm text-[#ECECEE] placeholder:text-[#71717A] focus:outline-none focus:border-[#4ADE80]"
              />
            </div>
            <button
              type="submit"
              className="h-12 px-5 rounded-xl bg-[#4ADE80] hover:bg-[#3FCF72] text-[#052E16] font-semibold text-sm flex items-center justify-center gap-2 transition-colors cursor-pointer whitespace-nowrap"
            >
              <span>Generate Wiki</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => handleQuickIndex()}
              className="h-12 px-4 rounded-xl bg-[#141418] hover:bg-[#1E1E24] border border-[#27272F] text-[#D4D4DA] font-medium text-sm transition-colors cursor-pointer whitespace-nowrap"
            >
              Quick Ask
            </button>
          </form>

          {errorMessage && (
            <div className="p-3 rounded-xl bg-[#7F1D1D]/30 border border-[#991B1B] text-xs text-[#FCA5A5] text-left">
              {errorMessage}
            </div>
          )}

          {/* Sample Repos */}
          <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
            <span className="text-xs text-[#71717A]">Try:</span>
            {SAMPLE_REPOS.map((s) => (
              <button
                key={s.name}
                type="button"
                onClick={() => {
                  setUrl(s.url);
                  handleGenerateWiki(s.url);
                }}
                className="text-xs px-3 py-1 rounded-full bg-[#131316] hover:bg-[#1C1C22] border border-[#27272F] text-[#D4D4DA] transition-colors cursor-pointer"
              >
                {s.name}
              </button>
            ))}
          </div>
        </section>

        {/* Processed Wikis & Indexed Repositories Grid */}
        {recentRepos.length > 0 && (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Layers className="w-4 h-4 text-[#4ADE80]" />
                <h2 className="text-sm font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  Processed Repositories
                </h2>
              </div>
              <span className="text-xs text-[#71717A]">{recentRepos.length} available</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {recentRepos.map((repo) => {
                const fullName = `${repo.owner}/${repo.name}`;
                const hasWiki = wikiSet.has(fullName.toLowerCase());
                return (
                  <button
                    key={repo.id}
                    onClick={() => navigate(`/repo/${repo.id}`)}
                    className="group text-left p-4 rounded-xl bg-[#0D0D10] hover:bg-[#141418] border border-[#232328] hover:border-[#34343D] transition-all flex flex-col justify-between gap-3 cursor-pointer"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <FolderGit2 className="w-4 h-4 text-[#A1A1AA] group-hover:text-[#4ADE80] flex-none" />
                        <span className="font-semibold text-sm text-[#ECECEE] truncate">{fullName}</span>
                      </div>
                      <span
                        className={`text-[10px] font-medium px-2 py-0.5 rounded-full flex-none ${
                          hasWiki
                            ? 'bg-[#12261A] text-[#4ADE80] border border-[#1E3A2A]'
                            : 'bg-[#18181B] text-[#A1A1AA] border border-[#27272A]'
                        }`}
                      >
                        {hasWiki ? 'Wiki Ready' : 'Indexed'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-xs text-[#71717A]">
                      <span className="flex items-center gap-1">
                        <CheckCircle2 className="w-3.5 h-3.5 text-[#4ADE80]" />
                        Ready to explore
                      </span>
                      <ArrowRight className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 transition-opacity text-[#4ADE80]" />
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
