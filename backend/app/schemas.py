from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class CitationModel(BaseModel):
    path: str = Field(description="Exact file path as listed in the repository")
    start_line: int = Field(default=1, description="Starting line number")
    end_line: int = Field(default=1, description="Ending line number")


class RepoAnswerModel(BaseModel):
    title: str = Field(description="Clear document title answering the question, max 8 words")
    short_answer: str = Field(description="1 or 2 sentence direct summary")
    body: str = Field(description="Full markdown body containing sections, explanations, and optional Mermaid flowcharts")
    citations: list[CitationModel] = Field(default_factory=list, description="List of source file citations")


class RepoInfo(BaseModel):
    owner: str
    repo: str
    type: str = "github"
    token: str | None = None
    localPath: str | None = None
    repoUrl: str | None = None


class WikiPage(BaseModel):
    id: str
    title: str
    content: str
    filePaths: list[str] = Field(default_factory=list)
    importance: str = "medium"
    relatedPages: list[str] = Field(default_factory=list)


class WikiSection(BaseModel):
    id: str
    title: str
    pages: list[str] = Field(default_factory=list)
    subsections: list[str] | None = None


class WikiStructureModel(BaseModel):
    id: str
    title: str
    description: str
    pages: list[WikiPage] = Field(default_factory=list)
    sections: list[WikiSection] | None = None
    rootSections: list[str] | None = None


class WikiCacheData(BaseModel):
    wiki_structure: WikiStructureModel
    generated_pages: dict[str, WikiPage]
    repo_url: str | None = None
    repo: RepoInfo | None = None
    provider: str | None = None
    model: str | None = None


class WikiExportRequest(BaseModel):
    repo_url: str
    pages: list[WikiPage]
    format: Literal["markdown", "json"]


class ProcessedProjectEntry(BaseModel):
    id: str
    owner: str
    repo: str
    name: str
    repo_type: str = "github"
    submittedAt: int
    language: str = "en"


TaskStatus = Literal["queued", "running", "completed", "failed"]


class WikiTaskSubmitRequest(BaseModel):
    repo_url: str
    type: str = "github"
    provider: str = "openrouter"
    model: str | None = None
    language: str = "en"


class WikiTaskSubmitResult(BaseModel):
    task_id: str
    status: TaskStatus
    already_running: bool = False


class WikiTaskSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    owner: str
    repo: str
    repo_type: str = "github"
    language: str = "en"
    status: TaskStatus
    pages_done: int = Field(default=0, ge=0)
    pages_total: int = Field(default=0, ge=0)
    current_page_ids: list[str] = Field(default_factory=list)
    error: str | None = None
    submitted_at: int = Field(default=0, ge=0)

    @computed_field
    @property
    def name(self) -> str:
        return f"{self.owner}/{self.repo}"


class WikiTaskStatus(WikiTaskSummary):
    wiki_structure: WikiStructureModel | None = None


class ChatMessage(BaseModel):
    role: str
    content: str
    mode: Literal["normal", "deep_research"] = Field(default="normal")


class ChatCompletionRequest(BaseModel):
    repo_url: str
    type: str = "github"
    provider: str = "openrouter"
    model: str | None = None
    language: str = "en"
    messages: list[ChatMessage] = Field(default_factory=list)
