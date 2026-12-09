import { VoiceLabPanel } from "@/components/voice-lab/voice-lab-panel"
import { type FormEvent, useRef, useState } from "react"

import { useElementHeight } from "@/hooks/use-element-height"
import { DialogueDraftNotice } from "@/components/dialogue/dialogue-draft-notice"
import { AppHeader } from "@/components/app-header"
import { ConfirmationDialog } from "@/components/dialogs/confirmation-dialog"
import { ScriptSnapshotDialog } from "@/components/dialogs/script-snapshot-dialog"
import { VoiceStudioShell, WorkflowSectionPanel } from "@/components/layout/voice-studio-shell"
import { RenameVoiceDialog } from "@/components/dialogs/rename-voice-dialog"
import { AddVoicePanel } from "@/components/panels/add-voice-panel"
import { CostQuotaPanel } from "@/components/panels/cost-quota-panel"
import { GeneratedAudioPanel } from "@/components/panels/generated-audio-panel"
import { LatestGeneratedAudioPanel } from "@/components/panels/latest-generated-audio-panel"
import { ProviderKeysPanel } from "@/components/panels/provider-keys-panel"
import { PrepareAudioChoicePanel, type PrepareAudioWorkflow } from "@/components/panels/prepare-audio-choice-panel"
import { SampleProcessingPanel } from "@/components/panels/sample-processing-panel"
import { SpeechInputPanel } from "@/components/panels/speech-input-panel"
import { StudioOverviewPanel } from "@/components/panels/studio-overview-panel"
import { TranscriptPanel } from "@/components/panels/transcript-panel"
import { VoiceLibraryPanel } from "@/components/panels/voice-library-panel"
import { PlaybackControllerProvider, useHasPlaybackController } from "@/hooks/use-playback-controller"
import { useScrollIntoViewOnSignal } from "@/hooks/use-scroll-into-view-on-signal"
import { useVoiceLibraryPlayback } from "@/hooks/use-voice-library-playback"
import { useVoicePickerPreview } from "@/hooks/use-voice-picker-preview"
import { useGeneratedAudioPlayback } from "@/hooks/use-generated-audio-playback"
import { usePrepareAudioPlayback } from "@/hooks/use-prepare-audio-playback"
import { useAddVoicePlayback } from "@/hooks/use-add-voice-playback"
import { useVoiceStudioController } from "@/hooks/use-voice-studio-controller"
import type { GeneratedAudioScriptSnapshot } from "@/types"

function App() {
  const hasPlaybackController = useHasPlaybackController()

  if (!hasPlaybackController) {
    return (
      <PlaybackControllerProvider>
        <AppContents />
      </PlaybackControllerProvider>
    )
  }

  return <AppContents />
}

function AppContents() {
  const generationBar = useElementHeight()
  const [scriptSnapshotDialog, setScriptSnapshotDialog] = useState<GeneratedAudioScriptSnapshot | null>(null)
  const [prepareAudioWorkflow, setPrepareAudioWorkflow] = useState<PrepareAudioWorkflow | null>(null)
  const [generatedAudioAttentionSignal, setGeneratedAudioAttentionSignal] = useState(0)
  const [sampleProcessingAttentionSignal, setSampleProcessingAttentionSignal] = useState(0)
  const hasEnteredProcessAudioWorkflowRef = useRef(false)
  const {
    activeSectionId,
    applyUserTuningPreset,
    archiveStorageError,
    assignVoiceToSelection,
    canGenerate,
    canGenerateDialogueChanges,
    generateAllSpeech,
    cancelGeneration,
    characterCount,
    clearUserTuningPresetSelection,
    clearVoiceAssignments,
    confirmation,
    dialogue,
    dialogueSpeechSegmentCount,
    importDialogue,
    subtitleImport,
    sourceExpanded,
    setSourceExpanded,
    sourceError,
    dialogueRowStates,
    dialogueWorkspace,
    isDialogueConnecting,
    dialogueRevision,
    regenerateDialogueRow,
    regenerateDialogueVoiceRows,
    draftProviderChange,
    effectiveVoiceSettingsByVoiceId,
    estimatedCredits,
    estimatedCharacterCount,
    fullGenerationEstimate,
    generatedAudio,
    generationPendingStatus,
    handleGenerate,
    handleStorageLimitChange,
    handleTextSelectionChange,
    hasModelRate,
    isSpeechGenerating,
    latestGeneratedAudioItem,
    latestStorageError,
    metadata,
    naturalHandoffsEnabled,
    naturalHandoffsSaveError,
    naturalHandoffsUnsaved,
    multiVoiceSegmentResultUrls,
    multiVoiceSpeech,
    navigateToSection,
    providerKeys,
    providerTuning,
    requestClearGeneratedAudio,
    requestDeleteVoice,
    requestSaveVoiceTuningDraft,
    regenerateMultiVoiceSegment,
    regenerateMultiVoiceSegmentsForVoice,
    restoreScriptSnapshot,
    result,
    removeVoiceAssignment,
    sampleProcessing,
    saveNaturalHandoffsDefault,
    saveGeneratedSegmentTuningToVoice,
    sectionStatuses,
    selectedModel,
    selectedUserTuningPreset,
    scriptRestoreWarning,
    setNaturalHandoffsEnabled,
    setText,
    speech,
    speechError,
    speechErrorTitle,
    canResumeSpeech,
    resumeSpeechGeneration,
    speechStatus,
    text,
    textRef,
    textSelection,
    tuning,
    transcript,
    userTuningPresets,
    voiceInput,
    voiceAssignmentError,
    voiceAssignments,
    voiceAssignmentSpeechSegmentCount,
    voiceAssignmentsStale,
    updateVoiceAssignment,
    voiceLibrary,
    workflowSections,
  } = useVoiceStudioController()
  const voiceLibraryPlayback = useVoiceLibraryPlayback({
    isActive: activeSectionId === "voices",
    voices: voiceLibrary.voices,
  })
  const voicePickerPreview = useVoicePickerPreview({
    isActive: activeSectionId === "generate" && !isSpeechGenerating,
    voices: voiceLibrary.voices,
  })
  const generatedAudioPlayback = useGeneratedAudioPlayback({
    items: generatedAudio.generatedAudioItems,
    latestItem: latestGeneratedAudioItem,
    segmentResultUrls: multiVoiceSegmentResultUrls,
  })
  const isPrepareWorkflowSwitchDisabled =
    voiceInput.isUploading || voiceInput.isPreparingSample || voiceInput.isRecorderBusy || sampleProcessing.isProcessing
  const visiblePrepareAudioWorkflow = prepareAudioWorkflow ?? (sampleProcessing.job ? "processAudio" : null)
  const prepareAudioPlayback = usePrepareAudioPlayback({
    candidateResultUrls: sampleProcessing.candidateResultUrls,
    isActive: activeSectionId === "prepare" && visiblePrepareAudioWorkflow === "processAudio",
    isEnabled: !sampleProcessing.isProcessing,
    jobId: sampleProcessing.job?.id ?? null,
    processedResultUrl: sampleProcessing.resultUrl,
    sourcePreview: sampleProcessing.mediaSource.preview,
    voices: sampleProcessing.sourceVoices,
  })
  const addVoicePlayback = useAddVoicePlayback({
    isActive: activeSectionId === "prepare" && visiblePrepareAudioWorkflow === "addVoice",
    sourceLabel: voiceInput.voiceSampleInputMode === "record" ? "Recorded Voice Sample Preview" : "Uploaded Voice Sample Preview",
    sourceUrl: voiceInput.uploadPreviewUrl,
  })
  const generatedAudioAttentionRef = useScrollIntoViewOnSignal<HTMLElement>(generatedAudioAttentionSignal)
  const sampleProcessingAttentionRef = useScrollIntoViewOnSignal<HTMLDivElement>(sampleProcessingAttentionSignal)

  function handlePrepareAudioWorkflowSelect(workflow: PrepareAudioWorkflow) {
    if (isPrepareWorkflowSwitchDisabled) {
      return
    }
    setPrepareAudioWorkflow(workflow)
    if (workflow === "processAudio" && !hasEnteredProcessAudioWorkflowRef.current) {
      hasEnteredProcessAudioWorkflowRef.current = true
      if (!sampleProcessing.job) {
        sampleProcessing.handleSourceModeChange("upload")
      }
    }
  }

  function handleGenerateWithAttention(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault()
    if (!canGenerate) {
      return
    }
    if (dialogue.mode !== "dialogue") setGeneratedAudioAttentionSignal((currentSignal) => currentSignal + 1)
    handleGenerate()
  }

  function requestSampleProcessingAttention() {
    setSampleProcessingAttentionSignal((currentSignal) => currentSignal + 1)
  }

  return (
    <>
      <VoiceStudioShell
        activeSectionId={activeSectionId}
        header={<AppHeader />}
        onSectionChange={navigateToSection}
        sectionStatuses={sectionStatuses}
        sections={workflowSections}
      >
        <WorkflowSectionPanel activeSectionId={activeSectionId} id="overview">
          <StudioOverviewPanel sections={workflowSections} />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="prepare">
          <PrepareAudioChoicePanel
            disabled={isPrepareWorkflowSwitchDisabled}
            onSelect={handlePrepareAudioWorkflowSelect}
            selectedWorkflow={visiblePrepareAudioWorkflow}
          />

          {visiblePrepareAudioWorkflow === "addVoice" ? (
            <AddVoicePanel
              canUpload={voiceInput.canUpload}
              playback={addVoicePlayback}
              handleDiscardRecording={() => void voiceInput.handleDiscardRecording()}
              handleStartRecording={() => void voiceInput.handleStartRecording()}
              handleStopRecording={() => void voiceInput.handleStopRecording()}
              handleSampleModeChange={voiceInput.handleSampleModeChange}
              handleSampleWindowChange={voiceInput.handleSampleWindowChange}
              handleUpload={voiceInput.handleUpload}
              handleUploadFileSelect={voiceInput.handleUploadFileSelect}
              isRecorderBusy={voiceInput.isRecorderBusy}
              isRecording={voiceInput.isRecording}
              isPreparingSample={voiceInput.isPreparingSample}
              isUploading={voiceInput.isUploading}
              recorderError={voiceInput.recorderError}
              recorderStatus={voiceInput.recorderStatus}
              recordingDurationSeconds={voiceInput.recordingDurationSeconds}
              sampleLimits={voiceInput.sampleLimits}
              sampleMode={voiceInput.sampleMode}
              setUploadName={voiceInput.setUploadName}
              setUploadVoicePresetId={voiceInput.setUploadVoicePresetId}
              uploadDurationSeconds={voiceInput.uploadDurationSeconds}
              uploadError={voiceInput.uploadError}
              uploadFile={voiceInput.uploadFile}
              uploadName={voiceInput.uploadName}
              uploadPreviewUrl={voiceInput.uploadPreviewUrl}
              uploadVoicePresetId={voiceInput.uploadVoicePresetId}
              uploadWindow={voiceInput.uploadWindow}
              voicePresets={providerKeys.voicePresets}
              voiceSampleInputMode={voiceInput.voiceSampleInputMode}
            />
          ) : null}

          {visiblePrepareAudioWorkflow === "processAudio" ? (
            <SampleProcessingPanel
              attentionRef={sampleProcessingAttentionRef}
              isCollapsible={false}
              isExpanded
              onAttentionRequest={requestSampleProcessingAttention}
              onToggleExpanded={() => undefined}
              playback={prepareAudioPlayback}
              processing={sampleProcessing}
              voicePresets={providerKeys.voicePresets}
            />
          ) : null}
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="transcript">
          <TranscriptPanel transcript={transcript} voicePresets={providerKeys.voicePresets} />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="voices">
          <VoiceLibraryPanel
            activeProviderId={providerKeys.activeProviderId || null}
            defaultVoiceId={voiceLibrary.defaultVoiceId}
            isGenerating={speech.isGenerating}
            isProviderTuningLoading={
              providerKeys.providerStatus === "idle" || providerKeys.providerStatus === "loading"
            }
            isSettingDefault={voiceLibrary.isSettingDefault}
            isUpdatingVoice={voiceLibrary.isUpdatingVoice}
            onDeleteRequest={requestDeleteVoice}
            onRenameRequest={voiceLibrary.requestRename}
            onRetentionChange={(voice, cloudRetention) => void voiceLibrary.updateVoice(voice, { cloudRetention })}
            onSaveVoiceTuningRequest={requestSaveVoiceTuningDraft}
            onSelectVoice={voiceLibrary.setSelectedVoiceId}
            onSetDefault={(voice) => void voiceLibrary.setDefault(voice.id)}
            onUserTuningPresetApply={applyUserTuningPreset}
            onUserTuningPresetClear={clearUserTuningPresetSelection}
            playback={voiceLibraryPlayback}
            providerTuning={providerTuning}
            selectedVoiceId={voiceLibrary.selectedVoiceId}
            selectedUserTuningPreset={selectedUserTuningPreset}
            userTuningPresets={userTuningPresets}
            voiceError={voiceLibrary.voiceError}
            voicePresets={providerKeys.voicePresets}
            voices={voiceLibrary.voices}
            voiceStatus={voiceLibrary.voiceStatus}
          />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="lab">
          <VoiceLabPanel active={activeSectionId === "lab"} voices={voiceLibrary.voices} selectedVoiceId={voiceLibrary.selectedVoiceId}
            providerKey={providerKeys.activeProviderKey} onSaved={voiceLibrary.addSavedVoice} onGenerate={() => navigateToSection("generate")} />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="generate">
          <DialogueDraftNotice providerChange={draftProviderChange} conflict={dialogueWorkspace.conflict} error={dialogueWorkspace.error} disabled={isSpeechGenerating || dialogueWorkspace.isRestoring} onKeepCurrent={dialogueWorkspace.keepCurrent} onUseSaved={dialogueWorkspace.useSaved} />
          <SpeechInputPanel
            generationBar={{
              barRef: generationBar.ref,
              canCancel: speech.isGenerating || multiVoiceSpeech.canCancel,
              canGenerate: dialogue.mode === "dialogue" ? canGenerateDialogueChanges : canGenerate,
              canRegenerateAll: canGenerate,
              onRegenerateAll: generateAllSpeech,
              revision: dialogueRevision,
              isRestoring: isDialogueConnecting,
              pendingStatus: generationPendingStatus,
              error: speechError,
              errorTitle: speechErrorTitle,
              canResume: canResumeSpeech,
              onResume: () => void resumeSpeechGeneration(),
            }}
            sourceExpanded={sourceExpanded}
            onSourceExpandedChange={setSourceExpanded}
            onImportDialogue={importDialogue}
            onImportSubtitle={subtitleImport.importFile}
            isReadingSubtitle={subtitleImport.isReading}
            sourceError={sourceError}
            dialogueActions={{
              rowStates: dialogueRowStates,
              canRegenerate: canGenerate && dialogueRevision.canRevise,
              onRegenerate: regenerateDialogueRow,
              onRegenerateVoiceRows: regenerateDialogueVoiceRows,
              onSaveVoiceTuning: (voiceId, settings) => { void saveGeneratedSegmentTuningToVoice(voiceId, settings) },
              isSavingVoiceTuning: voiceLibrary.isUpdatingVoice,
              playback: generatedAudioPlayback,
            }}
            assignmentError={voiceAssignmentError}
            assignmentSpeechSegmentCount={voiceAssignmentSpeechSegmentCount}
            assignments={voiceAssignments}
            assignmentsStale={voiceAssignmentsStale}
            canGenerate={canGenerate}
            canGenerateChanges={canGenerateDialogueChanges}
            characterCount={characterCount}
            dialogue={dialogue}
            dialogueSpeechSegmentCount={dialogueSpeechSegmentCount}
            effectiveVoiceSettingsByVoiceId={effectiveVoiceSettingsByVoiceId}
            isGenerating={isSpeechGenerating}
            onAssignVoice={assignVoiceToSelection}
            onCancelGeneration={cancelGeneration}
            onClearAssignments={clearVoiceAssignments}
            onEditAssignmentVoice={updateVoiceAssignment}
            onGenerate={handleGenerateWithAttention}
            onRegenerateAll={generateAllSpeech}
            onNaturalHandoffsEnabledChange={setNaturalHandoffsEnabled}
            onSaveNaturalHandoffsDefault={saveNaturalHandoffsDefault}
            onRemoveAssignment={removeVoiceAssignment}
            onSourceVoiceChange={voiceLibrary.setSelectedVoiceId}
            onTextChange={setText}
            onTextSelectionChange={handleTextSelectionChange}
            providerTuningControls={providerTuning.controls}
            providerTuningDefaultValues={providerTuning.defaultValues}
            scriptRestoreWarning={scriptRestoreWarning}
            selectedVoice={voiceLibrary.selectedVoice}
            selectedText={textSelection.text}
            naturalHandoffsEnabled={naturalHandoffsEnabled}
            naturalHandoffsSaveError={naturalHandoffsSaveError}
            naturalHandoffsUnsaved={naturalHandoffsUnsaved}
            text={text}
            textRef={textRef}
            tuning={tuning}
            voices={voiceLibrary.voices}
            voicePickerPreview={voicePickerPreview}
          />

          <LatestGeneratedAudioPanel
            showGenerationProgress={dialogue.mode !== "dialogue"}
            showSegmentControls={dialogue.mode !== "dialogue" || !dialogueRevision.linked}
            activeProviderId={providerKeys.activeProviderId}
            attentionRef={generatedAudioAttentionRef}
            error={speechError}
            generationPendingStatus={generationPendingStatus}
            isDeleteDisabled={generatedAudio.generatedAudioMutation === "delete"}
            isSavingVoiceTuning={voiceLibrary.isUpdatingVoice}
            item={latestGeneratedAudioItem}
            playback={generatedAudioPlayback}
            onDelete={(id) => void generatedAudio.handleDeleteGeneratedAudio(id)}
            onRegenerateSegment={(segmentId, voiceId, voiceSettings) =>
              void regenerateMultiVoiceSegment(segmentId, voiceId, voiceSettings)
            }
            onRegenerateVoiceSegments={(voiceId, voiceSettings) =>
              void regenerateMultiVoiceSegmentsForVoice(voiceId, voiceSettings)
            }
            onRestoreScriptSnapshot={(item) => restoreScriptSnapshot(item.scriptSnapshot)}
            onSaveVoiceTuning={(voiceId, voiceSettings) =>
              void saveGeneratedSegmentTuningToVoice(voiceId, voiceSettings)
            }
            onViewScriptSnapshot={(item) => setScriptSnapshotDialog(item.scriptSnapshot)}
            providerTuningControls={providerTuning.controls}
            providerTuningDefaultValues={providerTuning.defaultValues}
            effectiveVoiceSettingsByVoiceId={effectiveVoiceSettingsByVoiceId}
            segmentResultUrls={multiVoiceSegmentResultUrls}
            status={speechStatus}
            storageError={latestStorageError}
            tuning={tuning}
            voices={voiceLibrary.voices}
          />
          <div aria-hidden="true" style={{ height: generationBar.height }} />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel activeSectionId={activeSectionId} id="archive">
          <GeneratedAudioPanel
            allItems={generatedAudio.generatedAudioItems}
            browserExportError={generatedAudio.browserExportError}
            browserExportLedger={generatedAudio.browserExportLedger}
            browserExportMutation={generatedAudio.browserExportMutation}
            browserExportPermission={generatedAudio.browserExportPermission}
            browserExportSupported={generatedAudio.browserExportSupported}
            browserExportTarget={generatedAudio.browserExportTarget}
            items={generatedAudio.generatedAudioItems}
            libraryStatus={generatedAudio.generatedAudioStatus}
            mutationStatus={generatedAudio.generatedAudioMutation}
            onBrowserExport={(item) => void generatedAudio.exportGeneratedAudioItemToBrowserDirectory(item)}
            onBrowserExportAll={() => void generatedAudio.exportAllGeneratedAudioToBrowserDirectory()}
            onBrowserExportFolderForget={() => void generatedAudio.forgetBrowserExportDirectory()}
            onBrowserExportFolderRefresh={() => void generatedAudio.refreshBrowserExportDirectory()}
            onBrowserExportFolderSelect={() => void generatedAudio.selectBrowserExportDirectory()}
            onClear={requestClearGeneratedAudio}
            onDelete={(id) => void generatedAudio.handleDeleteGeneratedAudio(id)}
            onRestoreScriptSnapshot={(item) => restoreScriptSnapshot(item.scriptSnapshot)}
            onServerExport={(id) => void generatedAudio.handleExportGeneratedAudioToServer(id)}
            onServerExportAll={() => void generatedAudio.handleExportAllGeneratedAudioToServer()}
            onServerExportStatusRefresh={() => void generatedAudio.refreshServerExportStatus()}
            onStorageLimitChange={handleStorageLimitChange}
            onViewScriptSnapshot={(item) => setScriptSnapshotDialog(item.scriptSnapshot)}
            persistenceMode={generatedAudio.generatedAudioPersistenceMode}
            playback={generatedAudioPlayback}
            serverExportError={generatedAudio.serverExportError}
            serverExportMutation={generatedAudio.serverExportMutation}
            serverExportStatus={generatedAudio.serverExportStatus}
            storageError={archiveStorageError}
            storageLimitBytes={generatedAudio.storageLimitBytes}
            usage={generatedAudio.generatedAudioUsage}
          />
        </WorkflowSectionPanel>

        <WorkflowSectionPanel
          activeSectionId={activeSectionId}
          className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
          id="provider"
        >
          <ProviderKeysPanel
            activeProvider={providerKeys.activeProvider}
            activeProviderKey={providerKeys.activeProviderKey}
            keySource={providerKeys.keySource}
            onClearProviderKey={providerKeys.clearProviderKey}
            onSaveProviderKey={providerKeys.saveProviderKey}
            providerError={providerKeys.providerError}
            providerStatus={providerKeys.providerStatus}
          />

          <CostQuotaPanel
            characterCount={estimatedCharacterCount}
            fullGenerationEstimate={fullGenerationEstimate}
            estimatedCredits={estimatedCredits}
            hasModelRate={hasModelRate}
            isCollapsible={false}
            isExpanded
            isGenerating={isSpeechGenerating}
            modelError={metadata.modelError}
            modelStatus={metadata.modelStatus}
            models={metadata.models}
            onModelChange={metadata.setSelectedModelId}
            onRefresh={() => {
              void metadata.loadSubscription()
              void metadata.loadModels()
            }}
            onToggleExpanded={() => undefined}
            providerLinks={providerKeys.activeProvider?.links ?? []}
            result={result}
            selectedModel={selectedModel}
            selectedModelId={metadata.selectedModelId}
            subscription={metadata.subscription}
            subscriptionError={metadata.subscriptionError}
            subscriptionStatus={metadata.subscriptionStatus}
          />
        </WorkflowSectionPanel>
      </VoiceStudioShell>
      <RenameVoiceDialog
        error={voiceLibrary.renameError}
        isSaving={voiceLibrary.isUpdatingVoice}
        name={voiceLibrary.renameName}
        onCancel={voiceLibrary.cancelRename}
        onNameChange={voiceLibrary.setRenameName}
        onSubmit={voiceLibrary.submitRename}
        voice={voiceLibrary.renameVoice}
      />
      <ScriptSnapshotDialog
        onOpenChange={(open) => {
          if (!open) {
            setScriptSnapshotDialog(null)
          }
        }}
        open={scriptSnapshotDialog !== null}
        snapshot={scriptSnapshotDialog}
      />
      <ConfirmationDialog confirmation={confirmation.confirmation} onCancel={confirmation.clearConfirmation} />
    </>
  )
}

export default App
