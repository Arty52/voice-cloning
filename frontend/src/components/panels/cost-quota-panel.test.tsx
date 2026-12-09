import { render, screen } from "@testing-library/react"
import { expect, it, vi } from "vitest"
import type { GeneratedResult } from "@/types"
import { CostQuotaPanel } from "./cost-quota-panel"

it("distinguishes selective revision cost from regenerating the complete recording", () => {
  render(<CostQuotaPanel characterCount={8} estimatedCredits={4} fullGenerationEstimate={{ characterCount: 1600, credits: 800 }}
    hasModelRate={false} isExpanded isGenerating={false} modelError={null} modelStatus="success" models={[]}
    onModelChange={vi.fn()} onRefresh={vi.fn()} onToggleExpanded={vi.fn()} providerLinks={[]} result={null}
    selectedModel={null} selectedModelId="" subscription={null} subscriptionError={null} subscriptionStatus="success" />)
  expect(screen.getByText("Generate Changes")).toBeVisible()
  expect(screen.getByText("~4")).toBeVisible()
  expect(screen.getByText(/Regenerate All uses/)).toHaveTextContent("1,600 characters (~800 credits)")
})

it("shows synthesis usage independently of total recording characters", () => {
  render(<CostQuotaPanel characterCount={0} estimatedCredits={0} hasModelRate={false} isExpanded isGenerating={false}
    modelError={null} modelStatus="success" models={[]} onModelChange={vi.fn()} onRefresh={vi.fn()} onToggleExpanded={vi.fn()}
    providerLinks={[]} result={{ characterCount: 1600, multiVoiceMetadata: { synthesizedCharacterCount: 8 } } as GeneratedResult}
    selectedModel={null} selectedModelId="" subscription={null} subscriptionError={null} subscriptionStatus="success" />)
  expect(screen.getByText("8")).toBeVisible()
  expect(screen.queryByText("1,600")).not.toBeInTheDocument()
})

it("shows voice limits separately and preserves unknown limits", () => {
  const props = { characterCount: 1, estimatedCredits: 1, hasModelRate: false, isExpanded: true, isGenerating: false,
    modelError: null, modelStatus: "success" as const, models: [], onModelChange: vi.fn(), onRefresh: vi.fn(), onToggleExpanded: vi.fn(),
    providerLinks: [], result: null, selectedModel: null, selectedModelId: "", subscriptionError: null, subscriptionStatus: "success" as const }
  const view = render(<CostQuotaPanel {...props} subscription={null} />)
  expect(screen.getByText("Voice Slots")).toBeVisible()
  expect(screen.getByText("Voice Operations")).toBeVisible()
  expect(screen.getAllByText("Unknown")).toHaveLength(2)
  view.rerender(<CostQuotaPanel {...props} subscription={{ available: true, error: null, tier: "starter", status: "active", characterCount: 0,
    characterLimit: 1000, remainingCharacters: 1000, canExtendCharacterLimit: false, maxCreditLimitExtension: null, nextCharacterCountResetUnix: null,
    voiceSlotsUsed: 10, voiceLimit: 10, voiceAddEditCounter: 60, maxVoiceAddEdits: 65 }} />)
  expect(screen.getByText("10 / 10")).toBeVisible()
  expect(screen.getByText("60 / 65")).toBeVisible()
})
