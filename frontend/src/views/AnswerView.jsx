import React, { useState, useEffect, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  BookOpen,
  MessageSquare,
  Plus,
  Download,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  Send,
  Loader2,
  CheckCircle2,
  Sparkles,
  AlertTriangle,
} from 'lucide-react';
import { apiClient } from '@/api/client';
import MarkdownRenderer from '@/components/MarkdownRenderer';
import FileViewerModal from '@/components/FileViewerModal';

export default function AnswerView() {
  const { repoId } = useParams();
  const navigate = useNavigate();

  const [repoInfo, setRepoInfo] = useState(null);
  const [wikiCache, setWikiCache] = useState(null);
  const [activePageId, setActivePageId] = useState(null);
  const [mode, setMode] = useState('ask');
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const [isGeneratingWiki, setIsGeneratingWiki] = useState(false);
  const [wikiProgress, setWikiProgress] = useState(null);
  const stopWikiStreamRef = useRef(null);

  const [question, setQuestion] = useState('');
  const [isAsking, setIsAsking] = useState(false);
  const [nodeSteps, setNodeSteps] = useState([]);
  const [answerText, setAnswerText] = useState('');
  const [citations, setCitations] = useState([]);
  const [askError, setAskError] = useState('');
  const [askMeta, setAskMeta] = useState(null);
  const [qaHistory, setQaHistory] = useState([]);
  const stopAskStreamRef = useRef(null);

  const [selectedCitation, setSelectedCitation] = useState(null);

  useEffect(() => {
    let active = true;
    apiClient.getRepo(repoId)
      .then(async (data) => {
        if (!active) return;
        const repo = data?.repo || data;
        setRepoInfo(repo);
        if (repo?.owner && repo?.name) {
          const shortName = repo.name.includes('/') ? repo.name.split('/').pop() : repo.name;
          const cached = await apiClient.getWikiCache(repo.owner, shortName);
          if (active && cached?.wiki_structure?.pages?.length) {
            setWikiCache(cached);
            setActivePageId(cached.wiki_structure.pages[0].id);
            setMode('wiki');
          }
        }
      })
      .catch((err) => {
        if (active) setAskError(err?.message || 'Failed to load repository.');
      });

    return () => {
      active = false;
      stopWikiStreamRef.current?.();
      stopAskStreamRef.current?.();
    };
  }, [repoId]);

  const handleGenerateWiki = async () => {
    if (!repoInfo?.url || isGeneratingWiki) return;
    setIsGeneratingWiki(true);
    setWikiProgress({ status: 'queued', pages_done: 0, pages_total: 0 });
    try {
      const sub = await apiClient.submitWikiTask(repoInfo.url);
      stopWikiStreamRef.current?.();
      stopWikiStreamRef.current = apiClient.streamWikiTask(sub.task_id, {
        onProgress: (st) => setWikiProgress(st),
        onDone: async () => {
          const shortName = repoInfo.name.includes('/') ? repoInfo.name.split('/').pop() : repoInfo.name;
          const cached = await apiClient.getWikiCache(repoInfo.owner, shortName);
          if (cached?.wiki_structure?.pages?.length) {
            setWikiCache(cached);
            setActivePageId(cached.wiki_structure.pages[0].id);
            setMode('wiki');
          }
          setIsGeneratingWiki(false);
        },
        onError: () => setIsGeneratingWiki(false),
      });
    } catch (_) {
      setIsGeneratingWiki(false);
    }
  };

  const handleExport = async (format) => {
    if (!wikiCache?.wiki_structure?.pages?.length || !repoInfo?.url) return;
    const shortName = repoInfo.name.includes('/') ? repoInfo.name.split('/').pop() : repoInfo.name;
    const blob = await apiClient.exportWiki(repoInfo.url, wikiCache.wiki_structure.pages, format);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${shortName}-wiki.${format === 'json' ? 'json' : 'md'}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleAsk = (e) => {
    e?.preventDefault();
    const q = question.trim();
    if (!q || isAsking) return;

    setMode('ask');
    setIsAsking(true);
    setNodeSteps([]);
    setAnswerText('');
    setCitations([]);
    setAskError('');
    setAskMeta(null);

    let fullAnswer = '';
    const collectedCitations = [];

    stopAskStreamRef.current?.();
    stopAskStreamRef.current = apiClient.askStream(repoId, q, repoId, {
      onStatus: (st) => {
        setNodeSteps((prev) => {
          const exists = prev.some((p) => p.step === st.step);
          if (exists) return prev.map((p) => (p.step === st.step ? st : p));
          return [...prev, st];
        });
      },
      onToken: (text) => {
        fullAnswer += text;
        setAnswerText(fullAnswer);
      },
      onCitation: (cit) => {
        collectedCitations.push(cit);
        setCitations([...collectedCitations]);
      },
      onDone: (done) => {
        setIsAsking(false);
        setAskMeta(done);
        setQaHistory((prev) => [
          { question: q, answer: fullAnswer, citations: [...collectedCitations] },
          ...prev.filter((item) => item.question !== q),
        ]);
      },
      onError: (err) => {
        setIsAsking(false);
        const parts = [err?.message || 'Failed to answer question.'];
        if (err?.hint) parts.push(err.hint);
        if (err?.requestId) parts.push(`ref: ${err.requestId}`);
        setAskError(parts.join(' — '));
      },
    });
  };

  const pages = wikiCache?.wiki_structure?.pages || [];
  const activePage = pages.find((p) => p.id === activePageId) || pages[0] || null;
  const repoDisplay = repoInfo
    ? (repoInfo.name?.includes('/') ? repoInfo.name : `${repoInfo.owner}/${repoInfo.name}`)
    : repoId;

  return (
    <div className="h-screen flex flex-col bg-[#0A0A0B] text-[#ECECEE] overflow-hidden">
      {/* Top Bar */}
      <header className="h-14 flex-none flex items-center justify-between px-4 sm:px-6 border-b border-[#232328] bg-[#0D0D10]">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
            className="p-2 rounded-md text-[#A1A1AA] hover:text-white hover:bg-[#18181B]"
          >
            {sidebarOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={() => navigate('/')}
            className="flex items-center gap-2 font-bold text-sm text-[#ECECEE] hover:text-[#4ADE80]"
          >
            <BookOpen className="w-4 h-4 text-[#4ADE80]" />
            <span className="hidden sm:inline">RepoAsk</span>
          </button>

          <span className="text-[#3F3F46]">/</span>
          <span className="text-xs sm:text-sm font-mono text-[#D4D4DA] truncate">{repoDisplay}</span>

          <div className="ml-2 flex items-center bg-[#141418] border border-[#27272F] rounded-md p-0.5">
            <button
              type="button"
              onClick={() => setMode('wiki')}
              className={`px-3 py-1 rounded text-xs font-medium flex items-center gap-1.5 transition-colors ${
                mode === 'wiki' ? 'bg-[#12261A] text-[#4ADE80]' : 'text-[#A1A1AA] hover:text-white'
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" />
              Wiki
            </button>
            <button
              type="button"
              onClick={() => setMode('ask')}
              className={`px-3 py-1 rounded text-xs font-medium flex items-center gap-1.5 transition-colors ${
                mode === 'ask' ? 'bg-[#12261A] text-[#4ADE80]' : 'text-[#A1A1AA] hover:text-white'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5" />
              Ask AI
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {pages.length > 0 && (
            <>
              <button
                type="button"
                onClick={() => handleExport('markdown')}
                className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-mono bg-[#141418] hover:bg-[#1E1E24] border border-[#27272F] text-[#D4D4DA]"
              >
                <Download className="w-3.5 h-3.5" />
                .md
              </button>
              <button
                type="button"
                onClick={() => handleExport('json')}
                className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-mono bg-[#141418] hover:bg-[#1E1E24] border border-[#27272F] text-[#D4D4DA]"
              >
                <Download className="w-3.5 h-3.5" />
                .json
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => navigate('/')}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md text-xs font-medium bg-[#141418] hover:bg-[#1E1E24] border border-[#27272F] text-[#ECECEE]"
          >
            <Plus className="w-3.5 h-3.5" />
            New Repo
          </button>
        </div>
      </header>

      {/* Main Body */}
      <div className="flex-1 flex min-h-0">
        {sidebarOpen && (
          <aside className="w-64 flex-none border-r border-[#232328] bg-[#0D0D10] overflow-y-auto p-4 space-y-6">
            <div>
              <div className="flex items-center justify-between mb-2.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#71717A]">
                  Wiki Pages
                </div>
                {pages.length > 0 && (
                  <div className="flex items-center gap-2 text-[10px] text-[#71717A]" title="Page priority">
                    <span className="inline-flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-[#4ADE80]" />High</span>
                    <span className="inline-flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-[#FBBF24]" />Med</span>
                  </div>
                )}
              </div>
              {pages.length > 0 ? (
                <div className="space-y-1">
                  {pages.map((page) => {
                    const isActive = mode === 'wiki' && activePage?.id === page.id;
                    const dotColor =
                      page.importance === 'high'
                        ? 'bg-[#4ADE80]'
                        : page.importance === 'low'
                        ? 'bg-[#71717A]'
                        : 'bg-[#FBBF24]';
                    return (
                      <button
                        key={page.id}
                        type="button"
                        onClick={() => {
                          setActivePageId(page.id);
                          setMode('wiki');
                        }}
                        className={`w-full text-left px-3 py-2 rounded-md text-xs font-medium flex items-center gap-2 transition-colors ${
                          isActive
                            ? 'bg-[#12261A] text-[#4ADE80] border border-[#1E3A2A]'
                            : 'text-[#D4D4DA] hover:bg-[#16161B]'
                        }`}
                      >
                        <span
                          className={`w-1.5 h-1.5 rounded-full flex-none ${dotColor}`}
                          title={`${page.importance} priority`}
                        />
                        <span className="truncate">{page.title}</span>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <div className="p-3 rounded-md bg-[#121215] border border-[#232328] space-y-2.5">
                  <p className="text-xs text-[#A1A1AA]">
                    No wiki generated yet for this repo.
                  </p>
                  <button
                    type="button"
                    onClick={handleGenerateWiki}
                    disabled={isGeneratingWiki}
                    className="taste-btn w-full px-3 rounded-md bg-[#4ADE80] hover:bg-[#3FCF72] disabled:opacity-50 text-[#052E16] font-semibold text-xs flex items-center justify-center gap-1.5"
                  >
                    {isGeneratingWiki ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>
                          {wikiProgress?.pages_total
                            ? `${wikiProgress.pages_done}/${wikiProgress.pages_total} pages`
                            : 'Generating...'}
                        </span>
                      </>
                    ) : (
                      <>
                        <Sparkles className="w-3.5 h-3.5" />
                        <span>Generate Wiki</span>
                      </>
                    )}
                  </button>
                </div>
              )}
            </div>

            {qaHistory.length > 0 && (
              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#71717A] mb-2">
                  Recent Questions
                </div>
                <div className="space-y-1">
                  {qaHistory.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        setMode('ask');
                        setQuestion(item.question);
                        setAnswerText(item.answer);
                        setCitations(item.citations);
                      }}
                      className="w-full text-left px-2.5 py-2 rounded-md text-xs text-[#A1A1AA] hover:text-white hover:bg-[#16161B] truncate"
                    >
                      {item.question}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </aside>
        )}

        <main className="flex-1 overflow-y-auto p-6 sm:p-10">
          <div className="max-w-4xl mx-auto">
            {mode === 'wiki' ? (
              activePage ? (
                <article className="space-y-6">
                  <div className="border-b border-[#232328] pb-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-xs text-[#4ADE80] font-mono uppercase tracking-wider mb-1">
                        {wikiCache?.wiki_structure?.title || repoDisplay}
                      </div>
                      <h1 className="text-2xl sm:text-3xl font-bold text-[#FAFAFA]">
                        {activePage.title}
                      </h1>
                    </div>
                    <span className="text-xs font-mono px-2.5 py-1 rounded bg-[#141418] border border-[#27272F] text-[#A1A1AA] capitalize">
                      {activePage.importance} priority
                    </span>
                  </div>

                  <MarkdownRenderer
                    content={activePage.content.replace(/^\s*#\s+[^\n]+\n+/, '')}
                    onCitationClick={(cit) => setSelectedCitation(cit)}
                  />

                  {activePage.filePaths?.length > 0 && (
                    <div className="pt-6 border-t border-[#232328]">
                      <div className="text-xs font-semibold uppercase tracking-wider text-[#71717A] mb-2.5">
                        Referenced Files
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {activePage.filePaths.map((fp) => (
                          <button
                            key={fp}
                            type="button"
                            onClick={() => setSelectedCitation({ path: fp, start_line: 1, end_line: 40 })}
                            className="inline-flex items-center gap-1.5 text-xs font-mono px-2.5 py-1.5 rounded bg-[#12261A] hover:bg-[#1a3825] border border-[#1E3A2A] text-[#4ADE80]"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            {fp}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </article>
              ) : (
                <div className="text-center py-20 space-y-4">
                  <BookOpen className="w-10 h-10 text-[#4ADE80] mx-auto" />
                  <h2 className="text-xl font-bold">No Wiki Generated Yet</h2>
                  <p className="text-sm text-[#A1A1AA] max-w-md mx-auto">
                    Generate a 4-node LangGraph wiki with Mermaid diagrams or switch to Ask AI for cited answers.
                  </p>
                  <button
                    type="button"
                    onClick={handleGenerateWiki}
                    disabled={isGeneratingWiki}
                    className="taste-btn px-5 rounded-md bg-[#4ADE80] hover:bg-[#3FCF72] text-[#052E16] font-semibold text-sm inline-flex items-center gap-2"
                  >
                    <Sparkles className="w-4 h-4" />
                    {isGeneratingWiki ? 'Generating Wiki...' : 'Generate Wiki'}
                  </button>
                </div>
              )
            ) : (
              <div className="space-y-6">
                <form onSubmit={handleAsk} className="flex gap-2.5">
                  <label htmlFor="ask-question-input" className="sr-only">Ask a question about the repository</label>
                  <input
                    id="ask-question-input"
                    type="text"
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder={`Ask anything about ${repoDisplay}...`}
                    className="flex-1 h-11 px-4 rounded-md bg-[#121215] border border-[#27272F] text-sm text-[#ECECEE] placeholder:text-[#71717A] focus:outline-none focus:border-[#4ADE80]"
                  />
                  <button
                    type="submit"
                    disabled={isAsking || !question.trim()}
                    className="taste-btn px-5 rounded-md bg-[#4ADE80] hover:bg-[#3FCF72] disabled:opacity-50 text-[#052E16] font-semibold text-sm flex items-center gap-2"
                  >
                    {isAsking ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                    <span>Ask</span>
                  </button>
                </form>

                {nodeSteps.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {nodeSteps.map((st, idx) => (
                      <div
                        key={idx}
                        className="inline-flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded bg-[#131316] border border-[#27272F] text-[#D4D4DA]"
                      >
                        {st.state === 'done' ? (
                          <CheckCircle2 className="w-3.5 h-3.5 text-[#4ADE80]" />
                        ) : (
                          <Loader2 className="w-3.5 h-3.5 text-[#4ADE80] animate-spin" />
                        )}
                        <span>{st.message || st.step}</span>
                      </div>
                    ))}
                  </div>
                )}

                {askError && (
                  <div className="p-3.5 rounded-md bg-[#7F1D1D]/30 border border-[#991B1B] text-xs text-[#FCA5A5] flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 flex-none" />
                    <span>{askError}</span>
                  </div>
                )}

                {askMeta?.degraded && (
                  <div className="p-3 rounded-md bg-[#78350F]/30 border border-[#92400E] text-xs text-[#FCD34D]">
                    Degraded mode ({askMeta.degraded_reason || 'quota'}): showing retrieved source snippets with verified citations.
                  </div>
                )}

                {answerText && (
                  <div className="p-6 rounded-lg bg-[#0D0D10] border border-[#232328] space-y-5">
                    <MarkdownRenderer
                      content={answerText}
                      onCitationClick={(cit) => setSelectedCitation(cit)}
                    />
                    {citations.length > 0 && (
                      <div className="pt-4 border-t border-[#232328]">
                        <div className="text-xs font-semibold uppercase tracking-wider text-[#71717A] mb-2">
                          Verified Citations
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {citations.map((c, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => setSelectedCitation(c)}
                              className="inline-flex items-center gap-1.5 text-xs font-mono px-2.5 py-1.5 rounded bg-[#12261A] hover:bg-[#1a3825] border border-[#1E3A2A] text-[#4ADE80]"
                            >
                              <FileText className="w-3.5 h-3.5" />
                              {c.path}:{c.start_line}-{c.end_line}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </main>
      </div>

      {selectedCitation && (
        <FileViewerModal
          repoId={repoId}
          repoUrl={repoInfo?.url}
          branch={repoInfo?.branch || 'main'}
          citation={selectedCitation}
          onClose={() => setSelectedCitation(null)}
        />
      )}
    </div>
  );
}
