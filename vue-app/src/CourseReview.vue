<script setup lang="ts">
import {computed,onUnmounted,ref,toRefs,watch} from 'vue'
import {api} from './api'
const props=defineProps<{courseId:string,lessonId:string,pageId:number,lesson:any}>()
const {courseId,lessonId,pageId,lesson}=toRefs(props),emit=defineEmits(['refresh'])
const busy=ref(false),error=ref(''),message=ref(''),panel=ref(''),player=ref<HTMLVideoElement>()
const refresh=async()=>emit('refresh')
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';message.value='';try{await fn()}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
function post(path:string,body:any={}){return api<any>(path,{method:'POST',body:JSON.stringify(body),signal:AbortSignal.timeout(1800000)})}
const versions=ref<any[]>([]),pronunciationOpen=ref(false),pronunciationLanguage=ref('zh-CN'),lexiconEntries=ref<any[]>([]),pronunciationSentences=ref<any[]>([]),pronunciationSubtitles=ref<any[]>([])
const pronunciationSentence=ref<any>(),pronunciationPreview=ref<any>(),pronunciationApplied=ref<any>(),pronunciationMode=ref('homophone_word'),phonemeAlphabet=ref('ipa_phoneme'),composeVideoPronunciation=ref(true)
const pronunciationForm=ref({id:'',displayTerm:'',spokenSpec:'',expected:'',forbidden:'',scope:'sentence',caseSensitive:false,enabled:true})
function pickPronunciationSentence(row:any){pronunciationSentence.value=row;pronunciationPreview.value=undefined;pronunciationApplied.value=undefined;const selected=window.getSelection()?.toString().trim()||'';pronunciationForm.value.id='lex-'+Date.now();pronunciationForm.value.displayTerm=selected&&row.text.includes(selected)?selected:''}
async function openPronunciation(){await run(async()=>{pronunciationOpen.value=true;const path=`/v1/mooc/courses/${courseId.value}/pronunciation-lexicon?lessonId=${lessonId.value}&page=${pageId.value}&language=${pronunciationLanguage.value}`;const result=await api<any>(path);versions.value=result.versions||[];lexiconEntries.value=result.entries;pronunciationSentences.value=result.sentences||[];pronunciationSubtitles.value=result.subtitles||[];if(pronunciationSentences.value.length)pickPronunciationSentence(pronunciationSentences.value[0])})}
function pronunciationEntry(){const value=pronunciationForm.value;return {id:value.id||'lex-'+Date.now(),displayTerm:value.displayTerm,spokenSpec:value.spokenSpec,language:pronunciationLanguage.value,mode:pronunciationMode.value==='phoneme'?phonemeAlphabet.value:pronunciationMode.value,asrExpectedForms:value.expected.split(/\n/).map(v=>v.trim()).filter(Boolean),forbiddenAsrForms:value.forbidden.split(/\n/).map(v=>v.trim()).filter(Boolean),scope:value.scope,caseSensitive:value.caseSensitive,enabled:value.enabled,...(value.scope==='lesson'||value.scope==='sentence'?{lessonId:lessonId.value}:{}),...(value.scope==='sentence'?{sentenceId:pronunciationSentence.value?.id}:{})}}
function pronunciationDictionary(){const entry=pronunciationEntry();return {entries:[...lexiconEntries.value.filter(row=>row.id!==entry.id),entry]}}
function editPronunciationEntry(entry:any){pronunciationMode.value=['ipa_phoneme','cmu_phoneme'].includes(entry.mode)?'phoneme':entry.mode;if(pronunciationMode.value==='phoneme')phonemeAlphabet.value=entry.mode;pronunciationForm.value={id:entry.id,displayTerm:entry.displayTerm,spokenSpec:entry.spokenSpec,expected:entry.asrExpectedForms.join('\n'),forbidden:entry.forbiddenAsrForms.join('\n'),scope:entry.scope,caseSensitive:entry.caseSensitive,enabled:entry.enabled};if(entry.sentenceId){const row=pronunciationSentences.value.find(s=>s.id===entry.sentenceId);if(row)pronunciationSentence.value=row}}
async function savePronunciationDictionary(){await run(async()=>{const saved=await api<any>(`/v1/mooc/courses/${courseId.value}/pronunciation-lexicon`,{method:'PUT',body:JSON.stringify(pronunciationDictionary())});lexiconEntries.value=saved.entries;message.value='发音词典已保存。'})}
async function previewPronunciation(){await run(async()=>{if(!pronunciationForm.value.id)pronunciationForm.value.id='lex-'+Date.now();pronunciationPreview.value=await post(`/v1/mooc/courses/${courseId.value}/pronunciation/preview`,{lessonId:lessonId.value,language:pronunciationLanguage.value,sentenceId:pronunciationSentence.value.id,lexicon:pronunciationDictionary()})})}
async function applyPronunciation(){await run(async()=>{pronunciationApplied.value=await post(`/v1/mooc/courses/${courseId.value}/pronunciation/apply`,{previewId:pronunciationPreview.value.previewId,lessonId:lessonId.value,language:pronunciationLanguage.value,sentenceId:pronunciationSentence.value.id,lexicon:pronunciationDictionary(),composeVideo:composeVideoPronunciation.value});message.value='已使用本次试听音频生成修订版并同步口型重绘，字幕正文保持不变。'})}
const riskReport=ref<any>(),autoHealReport=ref<any>(),riskPlayer=ref<HTMLVideoElement>(),riskInstruction=ref(''),riskSelected=ref<any>(),riskRevision=ref<any>(),riskCompare=ref(false)
const riskReasonNames:Record<string,string>={cue_offset:'动画动作时间偏差',static_animation:'动画持续静止',voice_identity:'声纹变化',hand_geometry:'手部比例异常',wrist_jump:'手腕位置跳变',number_conflict:'口播与页面数字冲突',speech_misreading:'讲稿与实际语音不一致',speech_rate_outside_range:'语速超出范围',abnormal_long_silence:'语音长时间静音',audio_peak_clipping:'音频峰值接近削波',black_screen:'黑屏',frozen_frame:'画面持续停帧',no_blink_12s:'超过 12 秒未检测到眨眼峰值',blink_rate_low:'眨眼频率偏低',upper_face_low_activity:'上半脸表情变化不足',upper_face_pixel_freeze:'上半脸画面冻结',face_expression_distortion:'面部表情畸变',identity_drift:'人物身份特征变化',edit_boundary_jump:'修改前后画面跳变',edit_boundary_unmeasurable:'修改位置缺少有效面部测量',face_unmeasurable:'无法可靠测量面部',lip_sync:'唇形与语音偏移'}
function riskReasonCodes(card:any){return [...new Set<string>(card.reasons.map((reason:any)=>String(reason.code)))]}
const riskCards=computed(()=>(riskReport.value?.cards||[]).filter((card:any)=>['P0','P1'].includes(card.severity)))
async function loadRiskReport(){await run(async()=>{riskReport.value=await api<any>(`/v1/mooc/courses/${courseId.value}/risk-report?lessonId=${lessonId.value}`);try{autoHealReport.value=await api<any>(`/v1/mooc/courses/${courseId.value}/auto-heal-report?lessonId=${lessonId.value}`)}catch{autoHealReport.value=null}})}
function seekRisk(card:any){riskSelected.value=card;if(riskPlayer.value){riskPlayer.value.currentTime=Math.max(0,card.startSec-1.5);void riskPlayer.value.play()}}
async function repairRisk(){await run(async()=>{const selected=riskSelected.value;const hasExplicitTime=/\d{1,2}:\d{2}\s*[-–—~～至到]/.test(riskInstruction.value);const range=selected&&!hasExplicitTime?{startSec:selected.startSec,endSec:selected.endSec}:{};riskRevision.value=await post(`/v1/mooc/courses/${courseId.value}/time-range-repair`,{lessonId:lessonId.value,...range,instruction:riskInstruction.value,enqueueHdRedraw:true,voiceProfile:hdVoiceProfile.value});if(riskRevision.value?.hdRedrawJob){hdActiveJob.value=riskRevision.value.hdRedrawJob;startHdPoll()}message.value=`局部返工状态：${riskRevision.value.status}；原始失败记录已保留。`;await refresh()})}
async function rollbackRisk(){await run(async()=>{riskRevision.value=await post(`/v1/mooc/courses/${courseId.value}/revisions/${riskRevision.value.id}/rollback`);riskCompare.value=false;message.value='已恢复原版本指针，原媒体保持原字节与时间戳。';await refresh()})}
const hdRedrawJobs=ref<any[]>([]),hdActiveJob=ref<any>(),hdRedrawMode=ref('expression_gesture'),hdVoiceProfile=ref('anchor_warm_female'),hdDisplayText=ref(''),hdShowAfter=ref(true)
const voiceCatalog=ref<any[]>([
  {id:'anchor_warm_female',label:'播音级温暖知性女声（李行老师 · 默认）'},
  {id:'sweet_gentle_female',label:'甜美温柔青年女声（李行老师 · 亲和版）'},
  {id:'cctv_male_broadcast',label:'央视级沉稳播音男声（陈老师 · 男）'},
])
let hdPollTimer:number|undefined
function stopHdPoll(){if(hdPollTimer){window.clearInterval(hdPollTimer);hdPollTimer=undefined}}
onUnmounted(stopHdPoll)
async function loadHdRedrawState(){
  try{const vr=await api<any>(`/v1/mooc/courses/${courseId.value}/voice-profiles`);if(vr?.voices?.length)voiceCatalog.value=vr.voices}catch{}
  try{
    const jr=await api<any>(`/v1/mooc/courses/${courseId.value}/hd-redraw/jobs`)
    hdRedrawJobs.value=jr?.jobs||[]
    if(!hdActiveJob.value&&hdRedrawJobs.value.length)hdActiveJob.value=hdRedrawJobs.value[0]
    if(hdRedrawJobs.value.some((j:any)=>j.status==='QUEUED'||j.status==='RUNNING'))startHdPoll()
  }catch{}
}
function startHdPoll(){
  if(hdPollTimer)return
  hdPollTimer=window.setInterval(async()=>{
    try{
      const jr=await api<any>(`/v1/mooc/courses/${courseId.value}/hd-redraw/jobs`)
      hdRedrawJobs.value=jr?.jobs||[]
      if(hdActiveJob.value){
        const cur=hdRedrawJobs.value.find((j:any)=>j.jobId===hdActiveJob.value.jobId)
        if(cur)hdActiveJob.value=cur
      }
      if(!hdRedrawJobs.value.some((j:any)=>j.status==='QUEUED'||j.status==='RUNNING'))stopHdPoll()
    }catch{stopHdPoll()}
  },3000)
}
async function submitHdRedrawJob(){
  await run(async()=>{
    const selected=riskSelected.value
    const ins=(riskInstruction.value||'').trim()
    const hasExplicitTime=/\d{1,2}:\d{2}\s*[-–—~～至到]/.test(ins)
    const range=selected&&!hasExplicitTime?{startSec:selected.startSec,endSec:selected.endSec}:(!hasExplicitTime?{startSec:30.0,endSec:36.0}:{})
    const res=await post(`/v1/mooc/courses/${courseId.value}/hd-redraw/jobs`,{
      lessonId:lessonId.value,mode:hdRedrawMode.value,voiceProfile:hdVoiceProfile.value,
      instruction:ins||'00:30-00:36 改成更自然的微笑并抬左手指向大屏',
      displayText:hdDisplayText.value.trim()||undefined,...range
    })
    hdActiveJob.value=res.job
    hdShowAfter.value=true
    hdRedrawJobs.value=[res.job,...hdRedrawJobs.value.filter((j:any)=>j.jobId!==res.job.jobId)]
    startHdPoll()
    message.value=`已提交 768×1344 高清 GPU 原位重绘任务（${res.job.jobId}），当前状态：${res.job.status}。`
  })
}
const highlight=computed(()=>{const t=pronunciationSentence.value?.text||'',w=pronunciationForm.value.displayTerm,i=t.indexOf(w);return w&&i>=0?[t.slice(0,i),w,t.slice(i+w.length)]:null})
watch([pronunciationForm,pronunciationMode,phonemeAlphabet,pronunciationLanguage,pronunciationSentence],()=>pronunciationPreview.value=undefined,{deep:true})
const tabs=['发音词典','风险抽检','动态课件','讲台布局'],scene=ref('jump'),word=ref(''),capture=ref<any>(),state=ref('')
watch(word,()=>capture.value=undefined)
const activeVideo=computed(()=>Object.values(lesson.value?.task?.outputs?.s5?.languages||{}).map((o:any)=>o.video).find(Boolean) as string|undefined)
const endpoint=computed(()=>`/v1/mooc/courses/${courseId.value}/lessons/${lessonId.value}/dynamic-pages/${pageId.value}`)
function choose(tab:string){panel.value=tab;state.value='';error.value='';message.value='';if(tab===tabs[0])openPronunciation();if(tab===tabs[1]){loadRiskReport();void loadHdRedrawState()};if(tab===tabs[3])readStage()}
function recordPage(){void run(async()=>{capture.value=undefined;state.value='正在核对讲解词';await api(endpoint.value,{method:'PUT',body:JSON.stringify({template:scene.value,word:word.value})});state.value='正在逐帧录制';await post(endpoint.value+'/capture');capture.value=await api(endpoint.value);state.value=''})}
function compare(){const t=riskPlayer.value?.currentTime||0;riskCompare.value=!riskCompare.value;const el=riskPlayer.value;if(el)el.onloadedmetadata=()=>{el.currentTime=t;void el.play()}}
const count=(level:string)=>riskCards.value.filter((c:any)=>c.severity===level&&c.resolved!==true&&!['resolved','fixed'].includes(c.status)).length
const nativeOpen=ref(false),nativeDeck=ref<any>(),nativeStatus=ref(''),chosenPage=ref(1),bindings=ref<string[]>([]),nativePreview=ref<any>()
const nativePath=computed(()=>`/v1/mooc/courses/${courseId.value}/lessons/${lessonId.value}/native-pptx`)
const nativeSentences=computed(()=>(nativeDeck.value?.sentences||[]).filter((r:any)=>r.pageId===chosenPage.value))
const clickCount=computed(()=>nativeDeck.value?.pages.find((p:any)=>p.pageId===chosenPage.value)?.clickCount||0)
const modality=ref('全部')
const groups=computed(()=>['全部',...(riskReport.value?.modalities||[])])
const filtered=computed(()=>riskCards.value.filter((c:any)=>modality.value==='全部'||c.modalities?.includes(modality.value)))
function resetBindings(){bindings.value=Array(clickCount.value).fill('');nativePreview.value=undefined;nativeStatus.value='请将每次点击绑定到对应讲稿'}
async function uploadDeck(event:Event){const file=(event.target as HTMLInputElement).files?.[0];if(!file)return
 await run(async()=>{nativeDeck.value=undefined;nativeStatus.value='正在读取动画树';const data=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(reader.error);reader.readAsDataURL(file)})
 nativeDeck.value=await post(nativePath.value,{data});chosenPage.value=nativeDeck.value.pages.find((p:any)=>p.clickCount)?.pageId||1;resetBindings()})}
async function nativeRecord(){await run(async()=>{nativeStatus.value='正在保存点击时间';await post(nativePath.value+'/bind',{pageId:chosenPage.value,sentenceIds:bindings.value});nativeStatus.value='正在导出原生图层并录制';nativePreview.value=await post(nativePath.value+'/preview',{pageId:chosenPage.value});nativeStatus.value='预览已生成'})}
const stage=ref<any>(),layout=ref('whiteboard_fusion'),speakerId=ref('teacher_a'),stageSegments=ref<any[]>([]),selectedSegIdx=ref(0),stagePreview=ref<any>(),previewEngine=ref('Vidu-S3-Avatar-Mini'),dualCwPlayer=ref<HTMLVideoElement>()
const stagePlayer=ref<HTMLVideoElement>(),stagePlaying=ref(false),stageTime=ref(0),stageDuration=ref(0),stageMuted=ref(false),stageNativeControls=ref(false)
const stageUrl=computed(()=>'/v1/mooc/courses/'+courseId.value+'/avatar-direction')
const labels:Record<string,string>={Idle_Center:'居中站立讲解',Point_Left_Slide:'指向左侧课件',Emphasis_TwoHands:'双手强调重点',Step_Shift:'讲台小幅移步'}
const exprLabels:Record<string,string>={warm_smile:'自然微笑',serious_focused:'专注讲解',neutral:'平和自然'}
const selectedSeg=computed(()=>stageSegments.value[selectedSegIdx.value]||null)
const selectedChoreoSeg=computed(()=>stage.value?.choreography?.segments?.[selectedSegIdx.value]||null)
const activeStagePage=computed(()=>panel.value===tabs[3]&&selectedSeg.value?.pageId?selectedSeg.value.pageId:pageId.value)
const stancePercent=computed(()=>{const cm=Number(selectedSeg.value?.shiftCm||0);return Math.max(12,Math.min(88,50+(cm/35)*36))})
function fmtClock(sec:number){const s=Math.max(0,Math.floor(sec||0));return String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')}
function toggleStagePlay(){const el=stagePlayer.value,cw=dualCwPlayer.value;if(!el)return;if(el.paused){void el.play();if(cw)void cw.play()}else{el.pause();if(cw)cw.pause()}}
function seekStageVideo(event:Event){const el=stagePlayer.value,cw=dualCwPlayer.value;if(!el)return;const val=Number((event.target as HTMLInputElement).value);el.currentTime=val;if(cw)cw.currentTime=val;stageTime.value=val}
function toggleStageMute(){const el=stagePlayer.value;if(!el)return;el.muted=!el.muted;stageMuted.value=el.muted}
function jumpToSegmentTime(row:any){const el=stagePlayer.value;if(el&&Number.isFinite(row.start)){el.currentTime=row.start;stageTime.value=row.start}}
function syncStageData(res:any){
 stage.value=res
 layout.value=['whiteboard_fusion','stage_screen_embedded','dual_stream','stage_split','large_lecturer'].includes(res.layout)?res.layout:'whiteboard_fusion'
 speakerId.value=res.speakerId==='teacher_b'?'teacher_b':'teacher_a'
 stageSegments.value=(res.segments||[]).map((row:any)=>({...row,expression:row.expression||'warm_smile',shiftCm:Number(row.shiftCm||0),hand:row.hand||'right'}))
 if(selectedSegIdx.value>=stageSegments.value.length)selectedSegIdx.value=0
 stagePreview.value=res.preview||null
}
function onStateChange(row:any){
 if(row.state==='Step_Shift'&&Math.abs(Number(row.shiftCm||0))<5)row.shiftCm=30
 else if(row.state==='Point_Left_Slide'&&Number(row.shiftCm||0)===0)row.shiftCm=-12
 else if(row.state==='Idle_Center'||row.state==='Emphasis_TwoHands')row.shiftCm=0
}
function readStage(){return run(async()=>{const res=await api<any>(stageUrl.value+'?lessonId='+encodeURIComponent(lessonId.value));syncStageData(res)})}
function saveStage(){return run(async()=>{state.value='正在保存智慧白板舞台模式、讲师身份与动作轨迹';const res=await post(stageUrl.value,{lessonId:lessonId.value,layout:layout.value,speakerId:speakerId.value,revision:stage.value.revision,segments:stageSegments.value});syncStageData(res);state.value='';message.value='已保存智慧教室舞台模式、讲师身份与 30fps 全景动作轨迹。'})}
function generateStagePreview(){return run(async()=>{state.value='正在加载 1920×1080 智慧白板 / 报告厅大屏正式成片';const res=await post(stageUrl.value+'/preview',{lessonId:lessonId.value,layout:layout.value,speakerId:speakerId.value,directorOverlay:false});stagePreview.value=res;state.value='';message.value='已加载智慧教室 1080p 正式成片，可直接在线播放审看走位、指向与口型。'})}
</script>
<template>
<section class="review">
<header><div><small>课程工作台　/　{{lessonId}}　·　第 {{activeStagePage}} 页</small><h2>课件制作与复核</h2></div><nav><button v-for="tab in tabs" :key="tab" :disabled="busy" :class="{chosen:panel===tab}" @click="choose(tab)">{{tab}}</button></nav></header>
<div v-if="busy" role="status">{{state||'正在读取课程资料…'}}</div><p role="alert" v-if="error">{{error}}</p><p v-if="message">{{message}}</p>
<div v-if="panel===tabs[0]" class="columns">
<aside><h3>讲稿与字幕 <small>{{pronunciationSentences.length}} 句</small></h3><p>在原句中选中需要调整的词语。</p>
<label>语言<select v-model="pronunciationLanguage" @change="openPronunciation"><option value="zh-CN">中文</option><option value="en-US">英语</option></select></label>
<div class="scroll"><article v-for="(row,i) in pronunciationSentences" :key="row.id" :class="{selected:row.id===pronunciationSentence?.id}" @mouseup="pickPronunciationSentence(row)"><small>第 {{i+1}} 句</small><p>{{row.text}}</p></article></div>
<details><summary>字幕与时间</summary><p v-for="sub in pronunciationSubtitles" :key="sub.sentenceId" @mouseup="pickPronunciationSentence(pronunciationSentences.find(s=>s.id===sub.sentenceId))">{{sub.start.toFixed(2)}} s　{{sub.text}}</p></details>
<details><summary>已保存的词条 · {{lexiconEntries.length}}</summary><button v-for="e in lexiconEntries" :key="e.id" @click="editPronunciationEntry(e)">{{e.displayTerm}} → {{e.spokenSpec}}</button></details></aside>
<main><h3>局部改音</h3><p class="hint">自动匹配相邻句响度，字幕保留原文。</p><p v-if="!pronunciationSentence&&!busy">本页暂无可编辑的讲稿。</p>
        <template v-if="pronunciationSentence"><p class="canonical-sentence"><span v-if="highlight">{{highlight[0]}}<mark>{{highlight[1]}}</mark>{{highlight[2]}}</span><span v-else>{{pronunciationSentence.text}}</span></p>
         <label>规范词语<input v-model="pronunciationForm.displayTerm"></label><label>输入方式<select v-model="pronunciationMode"><option value="homophone_word">同音词 / 示范词发音（如：按行走的行读）</option><option value="phoneme">英文音标 IPA / CMU（如：/paɪ æsk/）</option><option value="pinyin_inpaint">多音字拼音声调（如：李[x][íng]）</option><option value="alias_text">课堂自定义读法</option></select></label>
         <label v-if="pronunciationMode==='phoneme'">音标格式<select v-model="phonemeAlphabet"><option value="ipa_phoneme">IPA 国际音标</option><option value="cmu_phoneme">CMU ARPABET</option></select></label>
         <label>发音写法<input v-model="pronunciationForm.spokenSpec" :placeholder="pronunciationMode==='homophone_word'?'例如：按行走的行读 或 按 pie ask 读':pronunciationMode==='pinyin_inpaint'?'例如：李[x][íng]':pronunciationMode==='phoneme'?'例如：/paɪ æsk/ 或 P AY1 AE1 S K':'例如：y 估计值'"></label>
         <label>允许的听写形式（每行一项）<textarea v-model="pronunciationForm.expected" rows="2"/></label><label>禁止的误读（每行一项）<textarea v-model="pronunciationForm.forbidden" rows="2" placeholder="例如：APS 或 李航"/></label>
         <label>作用范围<select v-model="pronunciationForm.scope"><option value="sentence">本句</option><option value="lesson">本讲</option><option value="course">本课程</option><option value="global">全局</option></select></label><label><input type="checkbox" v-model="pronunciationForm.caseSensitive">区分英文大小写</label>
         <label><input type="checkbox" v-model="pronunciationForm.enabled">启用词条</label><label><input type="checkbox" v-model="composeVideoPronunciation">同步重绘数字人神经元口型画面</label>
         <button :disabled="busy" @click="savePronunciationDictionary">保存发音词典</button><button :disabled="busy" @click="previewPronunciation">单句试听并查看听写校验</button><button :disabled="busy||!pronunciationPreview?.verification?.passed" @click="applyPronunciation">仅局部应用本句并保留原字幕</button>
         <div v-if="pronunciationPreview"><audio :src="pronunciationPreview.audioUrl" controls/><p>听写：{{pronunciationPreview.asrText}}</p><p>校验：{{pronunciationPreview.verification.passed?'通过':'未通过'}} · 禁止误读命中 {{pronunciationPreview.verification.forbiddenHitCount}} 项 · 耗时 {{pronunciationPreview.elapsedSeconds.toFixed(2)}} 秒</p></div>
</template>
<details><summary>改音版本记录</summary><p v-for="v in versions" :key="v.afterTaskId"><a :href="'#/task?id='+v.afterTaskId">{{v.sentenceId}} · {{v.deltaSeconds.toFixed(2)}} 秒</a></p><p v-if="!pronunciationApplied">本次尚未提交修改。</p><p v-else>{{pronunciationApplied.revisionTaskId}} · {{pronunciationApplied.loudnessAndSplice.integratedLufs}} LUFS</p></details></main></div>
<div v-else-if="panel===tabs[1]&&riskReport" class="columns">
<aside><h3>六模态抽检</h3><div class="tags"><button v-for="g in groups" :key="g" :class="{chosen:modality===g}" @click="modality=g">{{g}}</button></div><p><b>P0　{{count('P0')}}</b>　<strong>P1　{{count('P1')}}</strong></p><p v-if="!filtered.length">暂无待抽检片段。</p>
<div class="scroll"><button class="risk" v-for="card in filtered" :key="card.id" @click="seekRisk(card)" :class="{selected:riskSelected?.id===card.id}"><img :src="card.thumbnailUrl" alt="关键帧"><span><small>{{card.severity}}　{{card.startSec.toFixed(1)}} – {{card.endSec.toFixed(1)}} s</small><br>{{riskReasonCodes(card).map(c=>riskReasonNames[c]||c).join('、')}}</span></button></div></aside>
<main><h3>片段复核 <small>复查占比 {{(riskReport.manualReviewRatio*100).toFixed(1)}}%</small></h3>
<p class="hint" v-if="autoHealReport?.autonomousSelfHeal">送审前自动自愈已完成：初始检出 {{autoHealReport.initialP0Count??0}} 项 P0 缺陷，自动局部修复后剩余 {{autoHealReport.finalP0Count??0}} 项 P0（零人工干预）。</p>
<p class="hint">{{count('P0')?'存在未处理的 P0，导出默认拦截。':'无 P0 拦截项。点击卡片，从片段前 1.5 秒播放。'}}</p>
<div class="tri" v-if="riskSelected"><strong>{{riskSelected.tier}}　{{riskSelected.modalities?.join(' / ')}}</strong><p>检测层级　{{riskSelected.layers?.join(' → ')}}　·　前后各 0.3 秒</p><img :src="riskSelected.thumbnailUrl" alt="告警前、中、后三帧"></div>
<div v-for="(fix,k) in riskReport.autoFixes" :key="k" class="hint">{{fix.tier}}　{{fix.operation.operation}} · 已执行 {{fix.attempts}} 次 · {{fix.passed?'偏移复检通过':'复检未通过，禁止发布'}}</div>
<video controls ref="riskPlayer" :src="riskCompare?activeVideo:riskReport.videoUrl" preload="metadata"/>
<div class="tags"><small>五类对话局部返工快捷示例：</small><button type="button" @click="riskInstruction='00:39-00:43 把“PyAsk”按音标“/paɪ æsk/”读'">改音+口型</button><button type="button" @click="riskInstruction='00:29-00:34 表情太严肃，改成亲切自然微笑'">改微笑表情</button><button type="button" @click="riskInstruction='00:06-00:12 动作改成迈步转身指向左侧课件再自然把手放下'">改转身指向</button><button type="button" @click="riskInstruction='00:40-01:00 把讲师换成男老师讲师B'">换讲师B授课</button><button type="button" @click="riskInstruction='00:19-00:40 修改第2页课件单位校验标题并重录本页动画'">改课件动画</button></div>
<label>局部返工指令<textarea v-model="riskInstruction" rows="2" placeholder="例如：00:40-01:00 把讲师换成男老师讲师B / 00:20-00:25 自然微笑，转身指向左侧白板再自然垂手"/></label>
<button class="primary" :disabled="busy||!riskInstruction" @click="repairRisk">提交局部返工</button>
<button :disabled="!riskRevision||!activeVideo||activeVideo===riskReport.videoUrl" @click="compare">{{riskCompare?'查看修改前':'查看修改后'}}</button>
<button :disabled="busy||!riskRevision?.newTaskId||riskRevision.status==='ROLLED_BACK'" @click="rollbackRisk">回滚本次修改</button>
<div class="segEditor" style="margin-top:16px">
<h4>768×1344 原生高清 GPU 原位重绘与真人播音队列</h4>
<div class="tags" style="margin-bottom:8px">
<label style="flex:1;min-width:180px">重绘任务类型<select v-model="hdRedrawMode"><option value="expression_gesture">原位表情 / 手势重绘（边界自动对齐）</option><option value="pronunciation_lip_redraw">单句改音 + 中英专词自动拆解 + 高清口型重绘</option><option value="speaker_swap">一键更换真人播音讲师身份</option></select></label>
<label style="flex:1;min-width:210px">真人播音音色<select v-model="hdVoiceProfile"><option v-for="v in voiceCatalog" :key="v.id" :value="v.id">{{v.label}}</option></select></label>
</div>
<label v-if="hdRedrawMode==='pronunciation_lip_redraw'">新讲解词（中英复合词如 PyAsk / DeepSeek / FastAPI 自动拆解音标）<input v-model="hdDisplayText" placeholder="例如：课堂答疑请打开PyAsk与DeepSeek查看实时解析。"/></label>
<div class="tags"><button type="button" class="primary" :disabled="busy" @click="submitHdRedrawJob">提交高清 GPU 重绘排队</button><button type="button" @click="loadHdRedrawState">刷新队列状态</button></div>
<div v-if="hdActiveJob" class="promptBox">
<strong>当前任务：{{hdActiveJob.jobId}}</strong> · 状态：<b>{{hdActiveJob.status}}</b>（{{hdActiveJob.progressPct??0}}%）· {{hdActiveJob.voiceLabel}}<br/>
<span>{{hdActiveJob.stageMessage}}</span>
<span v-if="hdActiveJob.metrics?.entrySSIM"><br/>入口无缝度 SSIM {{hdActiveJob.metrics.entrySSIM}} · 出口无缝度 SSIM {{hdActiveJob.metrics.exitSSIM}} · 区间外保留 {{hdActiveJob.metrics.outsideFramesUntouched}} 帧</span>
<div v-if="hdActiveJob.status==='COMPLETED'&&hdActiveJob.afterVideoUrl" style="margin-top:10px">
<div class="tags" style="margin-bottom:6px"><button type="button" :class="{chosen:!hdShowAfter}" @click="hdShowAfter=false">修改前原片</button><button type="button" :class="{chosen:hdShowAfter}" @click="hdShowAfter=true">修改后高清重绘版</button></div>
<video controls :src="hdShowAfter?hdActiveJob.afterVideoUrl:hdActiveJob.beforeVideoUrl" style="width:100%;border-radius:10px" preload="metadata"/>
</div>
</div>
<details v-if="hdRedrawJobs.length" style="margin-top:8px"><summary>GPU 重绘历史队列（{{hdRedrawJobs.length}} 条）</summary>
<button type="button" class="stageRow" v-for="j in hdRedrawJobs" :key="j.jobId" @click="hdActiveJob=j"><span>{{j.jobId}} · {{j.mode}} · {{j.startSec}}s–{{j.endSec}}s</span><span>{{j.status}} ({{j.progressPct}}%)</span></button>
</details>
</div></main></div>
<div v-else-if="panel===tabs[3]&&stage" class="columns">
<aside><h3>智慧教室与白板舞台</h3><label>课堂呈现模式<select v-model="layout"><option value="whiteboard_fusion">全画幅无框融合电子白板（1920×1080 · RVM 抠像）</option><option value="stage_screen_embedded">报告厅智慧大屏内嵌实景（1920×1080 · 讲师走动指向）</option><option value="dual_stream">双独立 1080p 全景流（高清课件流 + 讲师全景流）</option><option value="stage_split">传统双框分屏（兼容模式）</option><option value="large_lecturer">讲师侧栏（1920×1080）</option></select></label>
<label>授课讲师身份（支持一键换人）<select v-model="speakerId"><option value="teacher_a">讲师 A（李行老师 · 播音级温暖女声 · 768×1344 高清）</option><option value="teacher_b">讲师 B（陈老师 · 央视级沉稳男声 · 768×1344 高清）</option></select></label>
<div class="stageActions"><button class="primary" @click="saveStage" :disabled="busy">保存舞台模式与讲师设置</button><button @click="generateStagePreview" :disabled="busy">加载 1080p 正式成片审看</button></div>
<h3>讲台状态段 <small>共 {{stageSegments.length}} 段 · 上下滚动选择</small></h3>
<div class="scroll stageScroll"><button class="stageRow" v-for="(row,idx) in stageSegments" :key="row.start+'-'+idx" :class="{selected:idx===selectedSegIdx}" @click="selectedSegIdx=idx;jumpToSegmentTime(row)"><span><small>{{row.start.toFixed(2)}} – {{row.end.toFixed(2)}} 秒</small><br/><strong>{{labels[row.state]||row.state}}</strong></span><span class="segMeta">{{exprLabels[row.expression]||row.expression}}<br/>{{row.shiftCm>=0?'+':''}}{{Number(row.shiftCm||0).toFixed(0)}} cm</span></button></div>
<div v-if="selectedSeg" class="segEditor"><h4>编辑当前时间段（{{selectedSeg.start.toFixed(2)}} – {{selectedSeg.end.toFixed(2)}} 秒）</h4>
<label>动作状态<select v-model="selectedSeg.state" @change="onStateChange(selectedSeg)"><option value="Idle_Center">居中站立讲解</option><option value="Point_Left_Slide">指向左侧课件</option><option value="Emphasis_TwoHands">双手强调重点</option><option value="Step_Shift">讲台小幅移步</option></select></label>
<label>面部表情<select v-model="selectedSeg.expression"><option value="warm_smile">自然微笑</option><option value="serious_focused">专注讲解</option><option value="neutral">平和自然</option></select></label>
<label>讲台横向站位（{{selectedSeg.shiftCm>=0?'+':''}}{{selectedSeg.shiftCm}} cm，范围 ±35 cm）<input type="range" min="-35" max="35" step="1" v-model.number="selectedSeg.shiftCm"/></label>
<label v-if="selectedSeg.state==='Point_Left_Slide'">指向手臂<select v-model="selectedSeg.hand"><option value="right">右手自然指向左侧课件（默认）</option><option value="left">左手辅助指向</option></select></label></div></aside>
<main><h3>双画面讲台导演台 <small>1920 × 1080 · 30 fps</small></h3>
<div class="tags" v-if="stage.choreography">
<span>画面零重叠：{{stage.choreography.zones?.overlapPixels??0}} px</span>
<span>最大移步：{{(stage.choreography.bounds?.observedMaxShiftCm??0).toFixed(1)}} cm</span>
<span>移步平滑速度：{{(stage.choreography.bounds?.maxVelocityCmS??0).toFixed(1)}} cm/s</span>
<span>动作段数：{{stageSegments.length}} 段</span></div>
<div v-if="stagePreview?.video" class="stageVideoBox">
<div v-if="layout==='dual_stream'&&stagePreview.coursewareStreamVideo" style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
<video ref="dualCwPlayer" :src="stagePreview.coursewareStreamVideo" muted preload="metadata"/>
<video ref="stagePlayer" :controls="stageNativeControls" :src="stagePreview.video" preload="metadata" @click="toggleStagePlay" @play="stagePlaying=true" @pause="stagePlaying=false" @timeupdate="stageTime=stagePlayer?.currentTime||0" @loadedmetadata="stageDuration=stagePlayer?.duration||0"/>
</div>
<video v-else ref="stagePlayer" :controls="stageNativeControls" :src="stagePreview.video" preload="metadata" @click="toggleStagePlay" @play="stagePlaying=true" @pause="stagePlaying=false" @timeupdate="stageTime=stagePlayer?.currentTime||0" @loadedmetadata="stageDuration=stagePlayer?.duration||0"/>
<div class="customPlayerBar">
<button type="button" class="playBtn" @click="toggleStagePlay">{{stagePlaying?'暂停':'播放'}}</button>
<span class="clockText">{{fmtClock(stageTime)}} / {{fmtClock(stageDuration)}}</span>
<input type="range" class="scrubRange" min="0" :max="stageDuration||60" step="0.05" :value="stageTime" @input="seekStageVideo" aria-label="播放进度"/>
<button type="button" class="miniBtn" @click="toggleStageMute">{{stageMuted?'取消静音':'静音'}}</button>
<button type="button" class="miniBtn" @click="stageNativeControls=!stageNativeControls">{{stageNativeControls?'隐藏原生条':'原生控件'}}</button>
</div>
<p class="hint">{{stagePreview.note||'CPU 双画面讲台动态预演，待 GPU 恢复后接入 14B 神经口型与手势视频。'}}</p></div>
<div class="podium" :class="{side:layout==='large_lecturer'}">
<div :class="{pointActive:selectedSeg?.state==='Point_Left_Slide'}"><strong>课件区</strong><small>{{layout==='stage_split'?'1248 × 702 · [32, 120]':'1440 × 844 · [0, 0]'}}</small><em v-if="selectedSeg?.state==='Point_Left_Slide'">当前段指向目标高亮</em></div>
<div class="podiumAvatar"><strong>讲师讲台区</strong><small>{{layout==='stage_split'?'584 × 984 · 教室实景':'430 × 430 · 侧栏'}}</small><div class="stanceBadge"><span>{{labels[selectedSeg?.state||'Idle_Center']}}</span><span>{{exprLabels[selectedSeg?.expression||'warm_smile']}}</span></div><div class="stanceRail"><span class="stanceDot" :style="{left:stancePercent+'%'}"/></div><small>站位 {{(selectedSeg?.shiftCm||0)>=0?'+':''}}{{selectedSeg?.shiftCm||0}} cm</small></div>
<div><strong>独立字幕区（0 px 重叠）</strong><small>{{layout==='stage_split'?'1248 × 176 · [32, 856]':'1920 × 236 · [0, 844]'}}</small></div></div>
<details v-if="selectedChoreoSeg?.enginePrompts"><summary>查看高级引擎参数与 14B 动作提示词（GPU 恢复后直接调用）</summary>
<div class="tags" v-if="stage.choreography" style="margin-top:10px;margin-bottom:10px">
<span>3D-VAE 4k+1 分块：{{stage.choreography.vaeChunks?.length||0}} 块（{{stage.choreography.vaeAllAligned?'全部对齐':'待对齐'}}）</span>
<span>4 引擎 14B 提示词就绪</span></div>
<label>目标引擎<select v-model="previewEngine"><option value="Vidu-S3-Avatar-Mini">Vidu-S3-Avatar-Mini (16:9 宽屏动作状态机)</option><option value="LongCat-Video-Avatar-1.6">LongCat-Video-Avatar-1.6</option><option value="OmniAvatar-14B">OmniAvatar-14B</option><option value="InfiniteTalk">InfiniteTalk</option></select></label>
<p class="promptBox"><strong>正向提示：</strong>{{selectedChoreoSeg.enginePrompts[previewEngine]?.positivePrompt}}<br/><strong>参数提示：</strong>{{selectedChoreoSeg.enginePrompts[previewEngine]?.conditioningHint}}</p></details>
<div class="stageFooter"><button @click="choose(tabs[1])">前往风险抽检与局部返工</button></div></main></div>
<div v-else-if="panel===tabs[2]">
<div class="tags"><button :class="{chosen:!nativeOpen}" @click="nativeOpen=false">网页动画</button><button :class="{chosen:nativeOpen}" @click="nativeOpen=true">原生 PPTX 动画</button></div>
<div class="columns" v-if="nativeOpen"><aside><h3>上传演示文稿</h3><input type="file" accept=".pptx" @change="uploadDeck" :disabled="busy"><p>{{nativeStatus}}</p>
<template v-if="nativeDeck"><label>课件页面<select v-model.number="chosenPage" @change="resetBindings"><option v-for="p in nativeDeck.pages" :key="p.pageId" :value="p.pageId">第 {{p.pageId}} 页 · {{p.clickCount}} 次点击</option></select></label>
<h3>绑定讲稿</h3><label v-for="i in clickCount" :key="i">点击 {{i}}<select v-model="bindings[i-1]"><option value="">请选择讲稿</option><option v-for="s in nativeSentences" :key="s.sentence_id" :value="s.sentence_id">{{s.start.toFixed(2)}} 秒 · {{s.text}}</option></select></label>
<button :disabled="busy||bindings.some(v=>!v)" class="primary" @click="nativeRecord">保存并录制预览</button></template></aside>
<main><h3>原生图层预览 <small>1920 × 1080　·　30 fps</small></h3><template v-if="nativePreview"><video :src="nativePreview.video" controls/><p class="hint">录制 {{nativePreview.frames}} 帧 · {{nativePreview.effects.length}} 个动画动作</p><div class="tags"><span v-for="(e,i) in nativePreview.effects" :key="i">{{e.type}} · {{e.start.toFixed(2)}} s</span></div></template><p v-else class="empty">上传文件后选择页面，按讲稿顺序绑定动画。</p></main></div>
<div class="columns" v-else>
<aside><h3>页面模板</h3><button v-for="opt in [['jump','运动轨迹','起跳与速度变化'],['gradient','梯度下降','学习率与参数迭代'],['network','前向传播','逐层激活与信号传递']]" :key="opt[0]" class="scene" :class="{selected:scene===opt[0]}" @click="scene=opt[0];capture=undefined"><strong>{{opt[1]}}</strong><br><small>{{opt[2]}}</small></button>
<label>触发动作的讲解词<input v-model="word" placeholder="输入本页听写中的词语"></label>
<button class="primary" :disabled="busy||!word.trim()" @click="recordPage">绑定并录制预览</button></aside>
<main><h3>动态预览 <small>1920 × 1080　·　30 fps</small></h3>
<template v-if="capture"><video controls :src="capture.video" preload="auto" ref="player"/><p class="hint">已录制 {{capture.actualFrames}} 帧　·　「{{capture.word}}」于 {{capture.cue.timeSec.toFixed(2)}} 秒触发</p><a :href="capture.telemetry" target="_blank">查看逐帧记录</a></template>
<p v-else class="empty">选择模板并绑定讲解词后，可在这里预览 5 秒动画。</p></main></div>
</div></section></template>
<style scoped>
.review{
  --bg:#f7f6f2;--surface:#ffffff;--surface-alt:#fafaf7;--ink:#141e27;--ink-muted:#5c6b77;--border:#e5e3dc;--border-strong:#d4d1c8;
  --accent:#0f5c4e;--accent-hover:#0b473c;--accent-soft:#ebf5f2;--accent-border:#b7ddd3;--danger:#b43b2a;--danger-bg:#fdf2f0;
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Noto Sans CJK SC",sans-serif;
  color:var(--ink);background:var(--bg);border:1px solid var(--border);border-radius:20px;padding:24px;margin:16px auto;max-width:1240px;
  box-shadow:0 1px 2px rgba(15,23,42,.03),0 12px 32px rgba(15,23,42,.05);box-sizing:border-box;font-variant-numeric:tabular-nums
}
.review *{box-sizing:border-box}
.review header{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:22px;padding-bottom:16px;border-bottom:1px solid var(--border)}
.review h2{margin:4px 0 0;font-size:22px;font-weight:700;letter-spacing:-.02em;color:var(--ink)}
.review h3{margin:0 0 12px;font-size:15.5px;font-weight:650;letter-spacing:-.01em;color:var(--ink);display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.review p{margin:6px 0 12px;color:#374754}
.review small{font-size:12px;color:var(--ink-muted);font-weight:500}
.review nav{display:inline-flex;flex-direction:row;align-items:center;gap:4px;background:#eceae3;border-radius:12px;padding:4px;flex-wrap:wrap;width:auto}
.review button{
  border:1px solid var(--border-strong);border-radius:10px;padding:8px 14px;background:var(--surface);color:var(--ink);
  cursor:pointer;margin:0;font:inherit;font-size:13.5px;font-weight:500;transition:all .16s ease
}
.review button:hover:not(:disabled){border-color:#b8b4a8;background:#fcfcf9;transform:translateY(-.5px)}
.review nav button{background:transparent;border:0;margin:0;padding:7px 14px;border-radius:9px;color:#4a5864;width:auto;white-space:nowrap;font-weight:550;box-shadow:none}
.review nav button:hover:not(:disabled){background:rgba(255,255,255,.55);color:var(--ink);transform:none}
.review nav button.chosen{background:var(--surface);color:var(--accent);font-weight:650;box-shadow:0 1px 3px rgba(15,23,42,.08)}
.review .primary{background:var(--accent);color:#fff;border-color:var(--accent);box-shadow:0 1px 2px rgba(15,92,78,.2)}
.review .primary:hover:not(:disabled){background:var(--accent-hover);border-color:var(--accent-hover)}
.review .tags button.chosen{background:var(--accent);color:#fff;border-color:var(--accent)}
.review button:disabled{opacity:.48;cursor:not-allowed;transform:none}
.columns{display:grid;grid-template-columns:minmax(290px,.88fr) minmax(0,1.62fr);gap:20px;align-items:start}
.review main,.review aside{
  background:var(--surface);border-radius:16px;padding:20px;min-width:0;border:1px solid var(--border);
  box-shadow:0 1px 2px rgba(15,23,42,.03),0 6px 20px rgba(15,23,42,.035)
}
.scroll{max-height:370px;overflow:auto;padding-right:4px}
.scroll::-webkit-scrollbar{width:6px}.scroll::-webkit-scrollbar-thumb{background:#d7d4cb;border-radius:99px}
.review .risk,.review .scene,.review article{
  width:100%;text-align:left;padding:12px 14px;margin:0 0 8px;border:1px solid var(--border);border-radius:12px;cursor:pointer;background:var(--surface);transition:all .15s ease
}
.review .risk{display:flex;align-items:center;justify-content:space-between;gap:10px}
.review .selected,.review button.stageRow.selected{background:var(--accent-soft);border-color:var(--accent);box-shadow:0 0 0 2px rgba(15,92,78,.1)}
.risk img{width:34%;border-radius:8px;border:1px solid var(--border)}.risk span{flex:1}
.review video{width:100%;aspect-ratio:16/9;background:#0e1720;border-radius:12px;display:block;margin:0 0 12px;box-shadow:0 8px 24px rgba(15,23,42,.12)}
.review label{display:inline-block;width:48%;margin:6px 2% 10px 0;vertical-align:top;font-size:12.5px;font-weight:550;color:#415260}
.review aside label,.review label:has(textarea[placeholder^="03"]){width:100%;margin-right:0}
.review input:not([type=checkbox]):not([type=range]),.review select,.review textarea{
  display:block;width:100%;padding:9px 11px;border-radius:9px;border:1px solid var(--border-strong);font:inherit;font-size:13.5px;
  background:var(--surface);color:var(--ink);margin-top:6px;transition:border-color .15s ease,box-shadow .15s ease
}
.review input:not([type=checkbox]):not([type=range]):focus,.review select:focus,.review textarea:focus{
  outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(15,92,78,.13)
}
.hint,.empty,[role=status]{padding:11px 14px;background:var(--accent-soft);color:#124e43;border:1px solid var(--accent-border);border-radius:10px;font-size:13px;line-height:1.6}
.empty{padding:84px 24px;text-align:center;background:var(--surface-alt);border:1px dashed var(--border-strong);color:var(--ink-muted)}
.review b,[role=alert]{color:var(--danger)}
[role=alert]{background:var(--danger-bg);border:1px solid #f0c7c0;padding:10px 14px;border-radius:10px;font-size:13px}
.review strong{color:var(--ink);font-weight:650}
details{margin-top:14px;padding:10px 14px;background:var(--surface-alt);border:1px solid var(--border);border-radius:12px}
summary{cursor:pointer;font-size:13px;font-weight:600;color:#2c4252;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:'+ ';color:var(--accent);font-size:13px;font-weight:700}
details[open] summary:before{content:'- '}
mark{background:#fde69a;padding:1px 4px;border-radius:4px}
audio{width:100%;margin:8px 0}
.tags{display:flex;gap:7px;flex-wrap:wrap;margin:2px 0 16px}
.tags span,.review .tags button{font-size:12px;font-weight:550;padding:5px 11px;border-radius:999px;margin:0}
.tags span{background:#f2f1ec;color:#334756;border:1px solid var(--border)}
.tri img{display:block;width:100%;max-height:190px;object-fit:contain;border-radius:8px;border:1px solid var(--border)}
.tri p{font-size:12.5px;margin:4px 0}
.tri+video,.tri~video{max-height:220px}
.stageActions{display:grid;grid-template-columns:1fr;gap:8px;margin:10px 0 18px}
.stageActions button{width:100%;padding:9.5px 14px}
.review button.stageRow{
  width:100%;display:flex;justify-content:space-between;align-items:center;text-align:left;
  border:1px solid var(--border);border-radius:11px;padding:10px 12px;margin:0 0 8px;background:var(--surface);gap:10px
}
.review button.stageRow:hover:not(:disabled){border-color:#bfbcb2;background:#fcfcf9;transform:none}
.review button.stageRow strong{font-size:13.5px;color:var(--ink)}
.segMeta{font-size:12px;color:var(--ink-muted);text-align:right;line-height:1.45;white-space:nowrap}
.segEditor{
  margin-top:14px;padding:14px;background:var(--surface-alt);border:1px solid var(--border);border-radius:13px
}
.segEditor h4{margin:0 0 10px;font-size:13px;font-weight:700;color:var(--accent);letter-spacing:-.01em}
.segEditor input[type=range]{width:100%;accent-color:var(--accent);margin-top:8px;cursor:pointer}
.stageVideoBox{margin-bottom:16px}
.stageVideoBox video{margin-bottom:0;border-bottom-left-radius:0;border-bottom-right-radius:0;cursor:pointer}
.customPlayerBar{
  display:flex;align-items:center;gap:10px;padding:9px 12px;margin-bottom:12px;
  background:#141e27;color:#eef3f6;border-bottom-left-radius:12px;border-bottom-right-radius:12px;
  border-top:1px solid #263544
}
.customPlayerBar .playBtn,.customPlayerBar .miniBtn{
  padding:5px 11px;font-size:12px;border-radius:8px;border:1px solid #35495c;
  background:#1f2e3b;color:#f3f7fa;white-space:nowrap
}
.customPlayerBar .playBtn{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.customPlayerBar .playBtn:hover{background:var(--accent-hover)}
.customPlayerBar .miniBtn:hover{background:#293c4d;border-color:#496178;transform:none}
.customPlayerBar .clockText{font-size:12px;color:#b8cad7;white-space:nowrap;min-width:82px;text-align:center}
.customPlayerBar .scrubRange{flex:1;margin:0;accent-color:#2ac6a8;cursor:pointer}
.stageScroll{border-bottom:1px solid var(--border);padding-bottom:6px;box-shadow:inset 0 -14px 12px -12px rgba(20,30,39,.14)}
.stageFooter{margin-top:14px;display:flex;justify-content:flex-end}
.promptBox{
  font-size:12.5px;line-height:1.65;background:var(--surface);border:1px solid var(--border);border-radius:10px;
  padding:12px 14px;word-break:break-word;color:#2c3d4c;margin-top:8px
}
.podium{
  aspect-ratio:16/9;position:relative;background:linear-gradient(155deg,#f6f5f0,#eceae2);
  border:1px solid var(--border-strong);border-radius:14px;overflow:hidden;box-shadow:inset 0 1px 0 rgba(255,255,255,.7)
}
.podium>div{
  position:absolute;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;
  text-align:center;line-height:1.45;border-radius:10px;padding:10px;transition:all .2s ease
}
.podium>div:first-child{
  inset:11.111% auto auto 1.6667%;width:65%;height:65%;
  background:rgba(255,255,255,.92);color:var(--ink);border:1px solid #d9d6cd;box-shadow:0 4px 14px rgba(15,23,42,.06)
}
.podium>div.pointActive{border:2px solid var(--accent);background:var(--accent-soft);box-shadow:0 6px 18px rgba(15,92,78,.14)}
.podium>div.pointActive em{
  font-style:normal;font-size:11.5px;font-weight:600;background:var(--accent);color:#fff;padding:3px 10px;border-radius:999px;margin-top:3px
}
.podium>div.podiumAvatar{
  inset:4.444% auto auto 67.9167%;width:30.4167%;height:91.111%;
  background:linear-gradient(175deg,#e5f2ee,#d7ebe5);color:#0d463b;border:1px solid #b9dbd1;box-shadow:0 4px 14px rgba(15,92,78,.08)
}
.stanceBadge{
  display:inline-flex;flex-direction:column;align-items:center;gap:2px;
  font-size:11.5px;font-weight:600;line-height:1.35;background:rgba(255,255,255,.92);color:#0f5c4e;
  border:1px solid rgba(15,92,78,.16);padding:5px 12px;border-radius:12px;margin:4px 0;max-width:92%;white-space:nowrap
}
.stanceBadge span:last-child{font-size:11px;color:#3c6a60;font-weight:500}
.stanceRail{position:relative;width:82%;height:6px;background:rgba(15,92,78,.18);border-radius:999px;margin:8px 0 3px}
.stanceDot{
  position:absolute;top:-4px;width:14px;height:14px;margin-left:-7px;border-radius:50%;
  background:var(--accent);border:2.5px solid #fff;box-shadow:0 2px 6px rgba(15,92,78,.35);transition:left .2s ease
}
.podium>div:last-child{
  inset:79.259% auto auto 1.6667%;width:65%;height:16.296%;
  background:#18242e;color:#f1f5f9;border:1px solid rgba(255,255,255,.08);box-shadow:0 4px 14px rgba(15,23,42,.15)
}
.podium>div:last-child strong{color:#f8fafc;font-size:13px}
.podium>div:last-child small{color:#a8bbc9;font-size:11.5px}
.podium.side>div:first-child{inset:0 auto auto 0;width:75%;height:78.148%}
.podium.side>div.podiumAvatar{inset:19.07% auto auto 75.42%;width:22.396%;height:39.815%}
.podium.side>div:last-child{inset:78.148% auto auto 0;width:100%;height:21.852%}
@media(max-width:850px){.columns{grid-template-columns:1fr}.review label{width:100%}.review{padding:16px}}
</style>
