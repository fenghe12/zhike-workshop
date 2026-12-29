"""Current Codex plans source reuse inside the same actual normal edit worker."""
from pathlib import Path
import copy
import json
import ast

from .mooc_manim import write_json
from .mooc_media import _stamp
from .selected_media import selected_speech_paths
from .agent_request import checked_json
from .authoring_gateway import authoring_gateway

def plan_current_operation_components(runner,task,root,joint,gateway,progress=None):
    operation_id=task.get('inputs',{}).get('actualMoocOperationId')
    if operation_id is None:return None
    root=Path(root).resolve();state_file=Path(runner.settings.data_root)/'state.json'
    state=json.loads(state_file.read_text());course=state['moocCourses'][task['inputs']['moocCourseId']]
    owner=course['createdBy'];operations=[r for r in course.get('pendingOperationChecks',[])if r['id']==operation_id]
    if len(operations)!=1 or state['tasks'][task['id']]['createdBy']!=owner:raise ValueError('Actual normal component planning lacks the exact current owner/operation.')
    operation=operations[0];before_file=Path(operation['beforeSnapshot']).resolve();before=json.loads(before_file.read_text())
    request=json.loads((Path(operation['directory'])/'request.json').read_text())
    if request.get('requestedChange')!=operation.get('requestedChange')or not request.get('requestedChange'):
        raise ValueError('Actual component planning differs from the original normal HTTP edit.')
    lesson=joint['lessonId'];language=task['inputs']['moocContext']['language'];catalog=[];unavailable=[]
    for source_id,source_task in state['tasks'].items():
        if source_task.get('createdBy')!=owner or source_id==task['id']:continue
        if source_task.get('inputs',{}).get('moocLessonId')!=lesson:continue
        source_root=Path(runner.settings.artifact_root)/'tasks'/source_id
        source_joint=source_root/'s1/mooc/joint-plan.json'
        if not source_joint.is_file():continue
        try:paths=selected_speech_paths(source_root,language)
        except (RuntimeError,KeyError,FileNotFoundError)as error:
            unavailable.append({'actualTaskId':source_id,'actualUnavailableReason':str(error)});continue
        original=json.loads(source_joint.read_text());selection=json.loads(paths['selection'].read_text());composition=selection.get('composition',{})
        mixed_path=composition.get('actualManifest');mixed=json.loads(Path(mixed_path).read_text())if mixed_path and Path(mixed_path).is_file()else None
        pages=[]
        for actual_page in joint['pages']:
            matches=[p for p in original['pages']if p['page_id']==actual_page['page_id']]
            if not matches:continue
            page=matches[0]
            if [(s['id'],s['text'])for s in page['sentences']]!=[(s['id'],s['text'])for s in actual_page['sentences']]:continue
            pid=page['page_id'];wav=paths['directory']/'segments'/f'page_{pid:03d}.wav'
            word=wav.with_suffix('.words.json');timing=wav.with_suffix('.timing.json')
            if not all(p.is_file()for p in[wav,word,timing]):continue
            actual_mixed=next((p for p in mixed['pages']if p['page']==pid),None)if mixed else None
            pages.append({'page':pid,'actualSourcePage':page,'actualCurrentPage':actual_page,
                'actualSourceWave':_stamp(wav),'actualSourceRawWordRecord':_stamp(word),'actualSourceTiming':_stamp(timing),
                'actualSourceMixedPage':actual_mixed,'actualRawProjectionMethod':json.loads(word.read_text()).get('method'),
                'actualSourceSentenceAudioDirectory':str(paths['directory']/'sentence-audio')})
        if not pages:continue
        from .selected_parameterized_math import _reviewed_owned_quality_context
        quality=_reviewed_owned_quality_context(source_root,language,selection,paths)
        actual_ppt=(quality[0]['actualComposition']['ppt']if quality is not None else selection['ppt']['selectedPptx'])
        if not Path(actual_ppt).is_file():raise ValueError('The catalog actual currently selected PPT is absent.')
        catalog.append({'actualSourceTaskId':source_id,'actualSourceTaskRoot':str(source_root),
            'actualSourceJoint':_stamp(source_joint),'actualSelectedMediaRecord':_stamp(paths['selection']),
            'actualSelectedPptx':_stamp(actual_ppt),'actualSourceComposition':composition,
            'actualLegacySelectedPptxMetadata':selection.get('ppt',{}).get('selectedPptx'),
            'actualStandardAcceptanceFile':str(source_root/'mooc-checks/acceptance.json'),
            'actualSourcePages':pages,'actualNoQualificationInferredFromPresence':True})
    quality_sources=[]
    quality_receipts=[]
    for source_id,source_task in state['tasks'].items():
        if(source_task.get('createdBy')!=owner or source_task.get('inputs',{}).get('moocCourseId')!=course['id']or
           source_task.get('inputs',{}).get('moocLessonId')!=lesson):continue
        quality_folder=Path(runner.settings.artifact_root)/'tasks'/source_id/'s1/mooc/independent-qc-materialization'
        receipts=sorted(quality_folder.glob('page-*/actual-materialized-quality-component-source.json'))
        source_operation=source_task.get('inputs',{}).get('actualMoocOperationId')
        current_pending=(source_id==task['id']and source_operation==operation_id and
            any(row['id']==lesson and row.get('taskId')==source_id for row in course['lessons']))
        completed_rows=[row for row in course.get('operationValidations',[])if row['id']==source_operation]
        completed_prior=(source_id!=task['id']and source_task.get('status')=='completed'and len(completed_rows)==1and
            completed_rows[0].get('status')=='passed_actual_operation_checks'and
            not any(row['id']==source_operation for row in course.get('pendingOperationChecks',[])))
        if not(current_pending or completed_prior):
            for receipt in receipts:
                unavailable.append({'actualTaskId':source_id,'actualQualityMaterialReceipt':str(receipt),
                    'actualUnavailableReason':'This retained QC source is neither the exact current pending task nor a completed prior task with its exact passed operation. Its original files and failure remain unchanged.',
                    'actualRetainedTaskStatus':source_task.get('status'),'actualRetainedOperationId':source_operation})
            continue
        quality_receipts.extend((source_task,receipt)for receipt in receipts)
    for material_task,receipt in quality_receipts:
        from .mooc_actual_quality_materials import validate_quality_component_source
        material_root=Path(runner.settings.artifact_root)/'tasks'/material_task['id']
        material=validate_quality_component_source(runner,material_task,material_root,receipt)
        page=material['actualCurrentMaterialPage'];speech=material['actualSpeechMaterial'];avatar=material['actualAvatarMaterial']
        current=next((p for p in joint['pages']if p['page_id']==page['page_id']),None)
        if current is None or [(s['id'],s['text'])for s in current['sentences']]!=[(s['id'],s['text'])for s in page['sentences']]:continue
        quality_sources.append({'actualSourceTaskId':material_task['id'],'actualSourceTaskRoot':str(material_root),
            'actualTaskOwnedQualityMaterialReceipt':_stamp(receipt),'actualSourcePage':page,
            'actualSourceWave':speech['actualAfterPageWave'],'actualSourceRawWordRecord':speech['actualRawWords'],
            'actualSourceTiming':speech['actualPageTiming'],'actualSourceNormalizedAvatar':avatar['actualNormalizedPageVideo'],
            'actualSourceDirectory':str(Path(speech['actualAfterPageWave']['path']).parents[1]),
            'actualAvatarBinding':avatar['actualQualifiedComponentAvatarBinding'],
            'actualSourceFileVersions':material['actualSourceFileVersions'],
            'actualNoSelectionOrStageStatusInferred':True})
    quality_changes=[]
    owner_after_file=root/'s1/mooc/joint-override.json'
    owner_after=json.loads(owner_after_file.read_text())
    if len(owner_after['pages'])!=len(joint['pages']):raise ValueError('The actual owner-after/QC page count differs.')
    before_root=Path(runner.settings.artifact_root)/'tasks'/task['baseTaskId']
    before_voice=selected_speech_paths(before_root,language)
    for old,page in zip(owner_after['pages'],joint['pages']):
        if old['page_id']!=page['page_id']or [s['id']for s in old['sentences']]!=[s['id']for s in page['sentences']]:
            raise ValueError('Independent QC changed the original owner-after page/sentence identities.')
        edits=[{'id':a['id'],'oldText':a['text'],'text':b['text']}for a,b in zip(old['sentences'],page['sentences'])if a['text']!=b['text']]
        if not edits:continue
        pid=page['page_id'];avatar_dir=before_root/'runtime'/language/'s4_output/avatars'
        quality_changes.append({'page':pid,'actualSentenceEdits':edits,'actualOwnerAfterPage':old,
            'actualCurrentAfterQualityPage':page,'actualOriginalBaseTaskId':task['baseTaskId'],
            'actualOriginalBeforeVoiceDirectory':str(before_voice['directory']),
            'actualOriginalBeforePageWave':_stamp(before_voice['directory']/'segments'/f'page_{pid:03d}.wav'),
            'actualOriginalBeforeRawWords':_stamp(before_voice['directory']/'segments'/f'page_{pid:03d}.words.json'),
            'actualOriginalBeforeNativeVideo':_stamp(avatar_dir/'raw'/f'page_{pid:03d}.mp4'),
            'actualOriginalBeforeNativeAudioSnapshot':_stamp(avatar_dir/'raw'/f'page_{pid:03d}.audio.wav'),
            'actualOriginalBeforeNativeInputRecord':_stamp(avatar_dir/f'page_{pid:03d}.input.json'),
            'actualOriginalBeforeNativeNormalization':_stamp(avatar_dir/f'page_{pid:03d}.normalization.json'),
            'actualIndependentQualityRepairHistory':str(root/'s1/mooc/pre-render-joint-repair-history.json'),
            'actualNoNewOutputDeclared':True})
    existing_measurements=[];existing_native_inputs=[]
    for index_file in sorted((root/'s1/mooc/independent-qc-materialization').glob('page-*/independent-existing-sentence-asr/*/actual-existing-independent-ASR-input-index.json')):
        index=json.loads(index_file.read_text())
        if(index.get('actualTaskId')!=task['id']or index.get('actualOperationId')!=operation_id or index.get('actualLessonId')!=lesson):
            raise ValueError('An explicit existing ASR measurement input belongs to another current task/operation/lesson.')
        if index.get('actualInputKind')!='actual_existing_complete_unchanged_sentence_ASR_measurement':
            raise ValueError('The actual existing measurement input type is unknown.')
        for name,version in index['actualRecoveryCandidate']['sourceFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('An actual existing recovery measurement source changed.')
        existing_measurements.append({'actualInputIndex':_stamp(index_file),'page':index['page'],
            'actualExistingSpeechRecovery':index['actualRecoveryCandidate'],
            'actualNoNewModelOutputOrQaInferred':True})
    for index_file in sorted((root/'s1/mooc/independent-qc-materialization').glob('page-*/actual-existing-native-postprocess-input-index.json')):
        index=json.loads(index_file.read_text());source=index['actualExistingNativePostprocessing']
        if(index.get('actualTaskId')!=task['id']or index.get('actualOperationId')!=operation_id or index.get('actualLessonId')!=lesson or
           index.get('actualInputKind')!='actual_existing_completed_native_with_failed_CPU_postprocess'):
            raise ValueError('An explicit existing native CPU-postprocess input belongs to another current task/operation/type.')
        for name,version in source['actualSourceFileVersions'].items():
            if _stamp(name)!=version:raise ValueError('An actual completed native source changed before its explicit selection.')
        existing_native_inputs.append({'actualInputIndex':_stamp(index_file),'page':index['page'],
            'actualExistingNativePostprocessing':source,'actualNoNewNativeCallInferred':True})
    planning=root/'s1/mooc/qualified-component-planning';planning.mkdir(parents=True,exist_ok=True)
    number=1
    while(planning/f'round-{number:03d}').exists():number+=1
    directory=planning/f'round-{number:03d}';directory.mkdir()
    context={'actualCurrentTaskId':task['id'],'actualBaseTaskId':task['baseTaskId'],'actualOperationId':operation_id,
        'actualCourseId':course['id'],'actualLessonId':lesson,'language':language,'actualCurrentJoint':str(root/'s1/mooc/joint-plan.json'),
        'actualRequestedChange':operation['requestedChange'],'actualBeforeSnapshot':str(before_file),
        'actualBeforeTaskIds':{lid:row['taskId']for lid,row in before['lessons'].items()},
        'actualCandidateCatalog':catalog,'actualUnavailableSources':unavailable,
        'actualPhysicallyCompleteTaskOwnedQualitySources':quality_sources,
        'actualIndependentQualityRepairsRequiringSourceDecision':quality_changes,
        'actualExistingIndependentSentenceAsrRecoveryInputs':existing_measurements,
        'actualExistingCompletedNativeCpuPostprocessInputs':existing_native_inputs,
        'actualNoSourceTaskStatusOrPriorScopePromoted':True}
    context_file=directory/'actual-normal-request-and-source-catalog.json';write_json(context_file,context)
    from .mooc_qualified_revision_assets import component_choice_contract
    contract=component_choice_contract()
    write_json(directory/'actual-current-component-contract.json',contract)
    prompt=('ACTUAL_NORMAL_EDIT_COMPONENT_PLANNER_V1\n'
        'You are the actual current Codex author planning this SAME normal HTTP edit, not a hidden replacement model. '
        'Read the complete current after joint, exact owner request/before and actual source catalog. '
        'Plan every current page: reuse original unchanged components, explicitly select genuinely compatible existing components, '
        'or declare genuinely new material necessary. Do not infer qualification from task status/file presence. '
        'Exact sentence text/order, original submitted speech, same real PCM/raw-word cohorts, photo/model/native inputs and configuration '
        'must actually match. Retain full native, recorded-input native and genuinely composite-native scopes separately. '
        'Inspect real launch/input/progress/normalization/segment source records; do not create an original generation event. '
        'When compatible real speech/avatar exists but a mathematical program needs the requested numerical/layout change, '
        'author the complete actual Cairo program in actualGeneratedMathPrograms rows '
        '{page,sourceText,className,actualTemplateSourceVersion}. The backend preserves your exact text in this task, '
        'adds its real file version and independent Root source review precedes execution. '
        'The matching page actualMathSource uses actualAuthoredProgramPage=page; do not invent a future rendered file. '
        'Root will independently review the complete immutable language/page/role/configuration/source mapping before reuse. '
        'A physically complete task-owned quality receipt is an explicit additional source, not a selected lecture. '
        'Use that actual source task ID (current pending source or exact genuinely completed prior after task) and actualTaskOwnedQualityMaterialReceipt=its real path; '
        'read the actual AvatarBinding and every source version. Never invent future assets. '
        'Return sourceMode=reuse_qualified_components with actualSourceAssetVersions, actualExpectedAvatarConfiguration and complete pages '
        'under the supplied component contract; pages use exact actual paths/versions, actualCurrentJointPage filled by the backend. '
        'If there is no complete compatible source for required material, return sourceMode=requires_real_generation, '
        'actualUnmatchedPages and an actualReason; the original real generation role then remains necessary. '
        'When the missing speech/avatar is exactly a recorded independent QC change listed in this context, '
        'return sourceMode=requires_actual_quality_material with actualQualityMaterialRequests rows. Each row contains '
        'page, exact actualSentenceEdits, actualNativeSpeed and its real JSON record/fieldPath source, '
        'choosing that numeric parameter explicitly for this new QC utterance; it does not establish the old page synthesis speed. '
        'actualExpectedAvatarConfiguration, actualOriginalNativeVideo/audioSnapshot/inputRecord/normalizationRecord/generationRecord '
        '(real path+bytes+modifiedNs dictionaries) and actualSourceFileVersions covering all original input/config/progress records. '
        'Do not put current material output versions into that request. The same actual worker will call existing real TTS/ASR/Lite, '
        'save its true files/call records and request a fresh planner decision with the physically complete source. '
        'No independent-QC unmatched page may fall through into unrelated full-course image/speech generation. '
        'If this same request already has a genuine failed material attempt and an indexed existing independent full-sentence ASR measurement, '
        'you may select actualExistingSpeechRecovery on that material request, exactly from actualExistingIndependentSentenceAsrRecoveryInputs. '
        'Keep the original QC request core/source versions unchanged; the recovery has its separate actual sourceFileVersions. '
        'The existing real sentence WAV and actual full-page/independent ASR records are then explicitly reused, without repeating model calls. '
        'If the same request already completed its actual short Lite inference but failed CPU postprocessing, '
        'select actualExistingNativePostprocessing exactly from actualExistingCompletedNativeCpuPostprocessInputs on that material request. '
        'This explicitly reuses the actual raw/completion/driver and starts only a new CPU output directory; never call Lite again. '
        'No path list is a general success; no generator self-score or before QA becomes after passed. '
        'No Q21/final acceptance decision here.\n'+json.dumps({'actualContext':str(context_file),
            'actualContract':contract,'actualOwnerRequestedChange':operation['requestedChange']},ensure_ascii=False))
    def validate(value):
        if value.get('sourceMode')=='requires_actual_quality_material':
            rows=value.get('actualQualityMaterialRequests',[]);allowed={row['page']:row for row in quality_changes}
            complete_pages={row['actualSourcePage']['page_id']for row in quality_sources}
            if not rows or len({row.get('page')for row in rows})!=len(rows):raise ValueError('The actual necessary quality-material request is empty or duplicated.')
            for row in rows:
                if row.get('page')in complete_pages:
                    raise ValueError('Actual compatible quality material for this page is already physically complete; do not request the same model calls again.')
                if row.get('page')not in allowed or row.get('actualSentenceEdits')!=allowed[row['page']]['actualSentenceEdits']:
                    raise ValueError('New quality material was requested outside the actual independently corrected sentence scope.')
                for key in ['actualNativeSpeed','actualNativeSpeedSource','actualExpectedAvatarConfiguration','actualOriginalNativeVideo',
                    'actualOriginalNativeAudioSnapshot','actualOriginalNativeInputRecord','actualOriginalNormalizationRecord',
                    'actualOriginalNativeGenerationRecord','actualSourceFileVersions']:
                    if key not in row:raise ValueError('The necessary actual quality material lacks original inputs: '+key)
                recovery=row.get('actualExistingSpeechRecovery')
                if recovery is not None:
                    candidates=[item for item in existing_measurements if item['page']==row['page']and item['actualExistingSpeechRecovery']==recovery]
                    if len(candidates)!=1:raise ValueError('The chosen existing-ASR recovery is not the exact actual indexed current input.')
                native=row.get('actualExistingNativePostprocessing')
                if native is not None:
                    candidates=[item for item in existing_native_inputs if item['page']==row['page']and item['actualExistingNativePostprocessing']==native]
                    if len(candidates)!=1:raise ValueError('The chosen completed native input is not the exact actual indexed current source.')
            return value
        if value.get('sourceMode')=='requires_real_generation':
            ids=value.get('actualUnmatchedPages',[])
            if not ids or any(pid not in[p['page_id']for p in joint['pages']]for pid in ids)or not value.get('actualReason'):
                raise ValueError('Actual new-generation planning scope/reason is incomplete.')
            return value
        if value.get('sourceMode')!='reuse_qualified_components':raise ValueError('The current Codex source-planning mode is unknown.')
        if not isinstance(value.get('actualSourceAssetVersions'),dict)or not value.get('actualExpectedAvatarConfiguration'):
            raise ValueError('The actual planned source versions or model configuration are missing.')
        rows=value.get('pages',[])
        if len(rows)!=len(joint['pages'])or [r.get('page')for r in rows]!=[p['page_id']for p in joint['pages']]:
            raise ValueError('The actual planner did not provide every page in the current order.')
        allowed={r['actualSourceTaskId']for r in catalog}|{r['actualSourceTaskId']for r in quality_sources}
        if any(r.get('actualSourceTaskId')not in allowed for r in rows):raise ValueError('A planned source task is not in the real same-owner matching catalog.')
        programs=value.get('actualGeneratedMathPrograms',[])
        if not isinstance(programs,list)or len({r['page']for r in programs})!=len(programs):
            raise ValueError('The actual newly authored mathematical program pages are duplicated or missing.')
        for program in programs:
            page=next((p for p in joint['pages']if p['page_id']==program['page']),None)
            if page is None or page['visualKind']!='manim' or not isinstance(program.get('sourceText'),str):
                raise ValueError('An actual newly authored Cairo program does not belong to a current mathematical page.')
            tree=ast.parse(program['sourceText'])
            if not isinstance(program.get('className'),str)or not any(isinstance(n,ast.ClassDef)and n.name==program['className']for n in tree.body):
                raise ValueError('The real authored mathematical class is absent from its source.')
            original=program['actualTemplateSourceVersion']
            if value['actualSourceAssetVersions'].get(original['path'])!=original:
                raise ValueError('The actual source program template/version is not declared.')
        for name,version in value['actualSourceAssetVersions'].items():
            if not Path(name).is_absolute()or str(Path(name).resolve())!=name:raise ValueError('Actual planned versions must use complete canonical paths.')
            if _stamp(name)!=version:raise ValueError('An actual planner-selected source version changed.')
        return value
    decision=checked_json(authoring_gateway(gateway),prompt,validate,directory/'actual-current-Codex-source-planner',max_output_tokens=262144)
    write_json(directory/'actual-source-planning-decision.json',decision)
    if decision['sourceMode']=='requires_actual_quality_material':
        from .mooc_actual_quality_materials import materialize_quality_component_source
        def material_progress(completed,total,page_id,step):
            if progress:progress(1,'running',min(99,round(25+completed/max(1,total)*20)),
                {'step':step,'page':page_id,'actualPhase':'necessary_quality_speech_avatar_materialization_before_source_plan',
                 'actualNoStage3Or4OutputOrFinalAcceptanceFilled':True})
        for spec in decision['actualQualityMaterialRequests']:
            materialize_quality_component_source(runner,task,root,joint,spec,material_progress)
        return plan_current_operation_components(runner,task,root,joint,gateway,progress)
    if decision['sourceMode']=='requires_real_generation':
        if any(pid in {row['page']for row in quality_changes}for pid in decision['actualUnmatchedPages']):
            raise ValueError('Actual independent-QC material needs real task-owned acquisition; no full-course generation substitution.')
        return None
    planned=copy.deepcopy(decision)
    for program in planned.get('actualGeneratedMathPrograms',[]):
        file=directory/'actual-authored-math-programs'/f'page_{program["page"]:03d}.py'
        file.parent.mkdir(parents=True,exist_ok=True)
        if file.exists()and file.read_text()!=program['sourceText']:
            raise ValueError('A previous actual same-request authored mathematical program differs; preserve the input.')
        if not file.exists():file.write_text(program['sourceText'])
        row=next(r for r in planned['pages']if r['page']==program['page'])
        if row['actualReuseMode']!='actual_new_render' or row['actualMathSource'].get('actualAuthoredProgramPage')!=program['page']:
            raise ValueError('The newly authored mathematical source is not explicitly bound to this requested new render.')
        row['actualMathSource'].update(source=str(file.resolve()),className=program['className'],
            actualCurrentCodexAuthoredProgram=True,actualTemplateSourceVersion=program['actualTemplateSourceVersion'])
        planned['actualSourceAssetVersions'][str(file.resolve())]=_stamp(file)
        row.setdefault('actualOriginalFileVersions',{})[str(file.resolve())]=_stamp(file)
    for file in[context_file,directory/'actual-current-component-contract.json',directory/'actual-source-planning-decision.json']:
        planned['actualSourceAssetVersions'][str(file.resolve())]=_stamp(file)
    choices={'actualCourseId':course['id'],'actualKind':operation['kind'],'actualRequestedChange':copy.deepcopy(operation['requestedChange']),
        'actualBeforeTaskIds':context['actualBeforeTaskIds'],'language':language,
        'actualLessonSources':{lesson:{k:copy.deepcopy(planned[k])for k in['pages','actualSourceAssetVersions','actualExpectedAvatarConfiguration']}},
        'actualPlannerInput':str(context_file),'actualPlannerResponse':str(directory/'actual-source-planning-decision.json'),
        'actualNoAfterAcceptanceGranted':True}
    choices_file=directory/'actual-worker-planned-component-choices.json';write_json(choices_file,choices)
    from .store import JsonStore
    store=JsonStore(state_file)
    def bind(data):
        current=data['tasks'][task['id']]
        if current['inputs'].get('actualMoocOperationId')!=operation_id or current['createdBy']!=owner:
            raise ValueError('Actual task/operation changed during same-worker component planning.')
        current['inputs'].update(qualifiedComponentRevisionChoices=str(choices_file),
            qualifiedComponentRevision={'plan':str(root/'s1/mooc/qualified-component-revision/actual-revision-plan.json')})
    store.transact(bind)
    task['inputs'].update(qualifiedComponentRevisionChoices=str(choices_file),
        qualifiedComponentRevision={'plan':str(root/'s1/mooc/qualified-component-revision/actual-revision-plan.json')})
    return choices_file
