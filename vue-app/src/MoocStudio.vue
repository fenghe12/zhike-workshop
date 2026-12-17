<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref} from 'vue'
import {api} from './api'
const request=ref(''),lessonCount=ref<number|undefined>(),pages=ref<number|undefined>(),courses=ref<any[]>([]),courseId=ref(''),data=ref<any>()
const sources=ref<any[]>([]),sourceIds=ref<string[]>([]),templates=ref<any[]>([]),templateId=ref('')
const busy=ref(false),error=ref(''),message=ref(''),tab=ref('lessons'),lessonId=ref(''),pageId=ref(1)
const planDraft=ref<any>(),script=ref(''),purpose=ref(''),contentSummary=ref(''),instruction=ref(''),selectedKind=ref('static'),exportUrl=ref('')
const versionTasks=ref<Record<string,any>>({}),versionReadErrors=ref<Record<string,string>>({})
import CourseReview from "./CourseReview.vue"
const editKindNames:Record<string,string>={script:'讲稿修改',parameter:'参数修改',layout:'布局修改',definition:'定义修改'}
const versionLanguageNames:Record<string,string>={'zh-CN':'中文','en-US':'英语','ja-JP':'日语','ko-KR':'韩语','de-DE':'德语','fr-FR':'法语','ru-RU':'俄语','es-ES':'西班牙语'}
const parameterNames:Record<string,string>={inputs:'输入值',weights:'权重',bias:'偏置',changedWeight:'修改的权重位置',weightTo:'目标权重',initial:'初始参数',center:'损失最小值位置',rate:'学习率',iterations:'本页更新次数',nodes:'流程节点',inputLabels:'输入符号',weightLabels:'权重符号',outputSymbol:'输出符号'}
const names:Record<string,string>={planning:'生成课程方案',planned:'待生成',running:'执行中',first_lecture_ready:'第一讲成片通过检查',preparing:'准备中',generating_content:'生成内容中',
 content_ready:'内容已生成，媒体待处理',speech_ready:'实际配音已生成',generating_media:'生成视频中',completed:'视频已生成',waiting_input:'等待讲者素材',
 waiting_review:'等待审阅',generated_pending_review:'已生成，待复核',failed:'需要处理',interrupted:'上次执行中断',waiting_dependency_update:'等待前置内容更新',waiting_reference_review:'检查前置引用更新',needs_regeneration:'待更新视频',queued:'排队中',processing:'生成中'}
const lesson=computed(()=>data.value?.lessons.find((l:any)=>l.id===lessonId.value))
const page=computed(()=>lesson.value?.narrative?.pages.find((p:any)=>p.page_id===pageId.value))
const preview=computed(()=>lesson.value?.previews?.find((p:any)=>p.page===pageId.value))
const planLessons=computed(()=>data.value?.plan?.lessons||[])
const checkNames:Record<string,string>={pending:'未检查',running:'检查中',passed:'通过',failed:'未通过',blocked:'受阻塞',pending_human:'待人工复核'}
const acceptanceRows=computed(()=>Object.values(data.value?.acceptance?.checks||{}).map((check:any)=>{
 const records=(data.value?.lessons||[]).map((l:any)=>({lesson:l.id,record:l.acceptance?.checks?.[check.id]}))
 return {...check,lectures:records.filter((r:any)=>r.record?.status!=='pending'&&r.record?.status),
  passedLectures:records.filter((r:any)=>r.record?.status==='passed').length}
}))
const firstFeatureDefinitions=[
 ['F01','整课规划与实际前置内容','按当前课程范围组织；本讲15分钟；不引用未生成内容'],
 ['F02','图解课件生成','按选定教学模板生成完整课件与关联数学动画'],
 ['F03','Manim数学可视化与审阅','函数、公式、参数、向量与矩阵；1920×1080、30fps；实际画面审阅'],
 ['F04','讲稿与画面协同','实际语音覆盖≥97%，识别精度≥95%，口述数字全部匹配'],
 ['F05','配音动画字幕数字人同步','音频与视频各840–960秒；10点误差上界≤0.3秒；口形偏移≤0.3秒'],
 ['F06','局部修改与关联更新','真实执行讲稿、参数、布局、定义4类修改；检查关联更新与媒体复用'],
 ['F07','成品与源文件交付','视频、PPTX、讲稿、音频、字幕及动画源码齐全；解压后逐项打开'],
 ['F08','统一审查与自动返工','全部适用检查通过；实际问题自动修订后复审；人工签收单独记录']]
const firstFeatureRows=computed(()=>firstFeatureDefinitions.map(([id,title,target])=>({id,title,target:id==='F01'?`当前${data.value?.requestedLessonCount??0}讲范围；本讲15分钟；不引用未生成内容`:target,
 ...(data.value?.firstLectureAcceptance?.features?.[id]||{status:'pending',summary:'尚无通过检查的实际产物。'})})))
const firstExportReady=computed(()=>firstFeatureRows.value.every(row=>row.id==='F07'||row.status==='passed'))
function versionStatus(value:string|undefined){return value?(names[value]||checkNames[value]||'状态未识别'):'状态未提供'}
const revisionRows=computed(()=>(data.value?.pageRevisions||[]).filter((row:any)=>planLessons.value.some((lesson:any)=>lesson.id===row.lessonId)).map((row:any)=>{
 const task=versionTasks.value[row.afterTaskId]
 return {...row,key:`${row.afterTaskId}:${row.lessonId}`,kindLabel:editKindNames[row.kind]||'修改类型未提供',statusLabel:versionStatus(task?.status||row.status),outputs:task?.outputs?.s5?.languages||{},readError:versionReadErrors.value[row.afterTaskId]}
}))
const retainedVersionRows=computed(()=>{
 const seen=new Set<string>()
 return (data.value?.retainedLessons||[]).filter((row:any)=>{
  const key=`${row.id||row.lessonId}:${row.taskId}`
  if(!row.taskId||seen.has(key)||!planLessons.value.some((lesson:any)=>lesson.id===(row.id||row.lessonId)))return false
  seen.add(key);return true
 }).map((row:any)=>{const task=versionTasks.value[row.taskId];return {...row,lessonId:row.id||row.lessonId,statusLabel:versionStatus(task?.status||row.status),outputs:task?.outputs?.s5?.languages||{},readError:versionReadErrors.value[row.taskId]}})
})
async function loadVersionTasks(course:any,requestSerial:number){
 const tasks:Record<string,any>={},errors:Record<string,string>={}
 for(const lesson of course.lessons||[])if(lesson.task?.id)tasks[lesson.task.id]=lesson.task
 const activeIds=new Set((course.lessons||[]).map((lesson:any)=>lesson.id))
 const revisions=(course.pageRevisions||[]).filter((row:any)=>activeIds.has(row.lessonId))
 const retained=(course.retainedLessons||[]).filter((row:any)=>activeIds.has(row.id||row.lessonId))
 const ids=[...new Set<string>([...revisions.flatMap((row:any)=>[row.beforeTaskId,row.afterTaskId]),...retained.map((row:any)=>row.taskId)].filter((id:any)=>typeof id==='string'&&id.length>0))]
 const results=await Promise.all(ids.map(async id=>{if(tasks[id])return{id,task:tasks[id]};try{return{id,task:await api<any>('/v1/tasks/'+encodeURIComponent(id))}}catch(error){return{id,error:(error as Error).message}}}))
 if(requestSerial!==serial)return
 for(const result of results){if(result.error)errors[result.id]=result.error;else tasks[result.id]=result.task}
 versionTasks.value=tasks;versionReadErrors.value=errors
}
let poll:ReturnType<typeof setTimeout>|undefined,serial=0
function title(id:string){return planLessons.value.find((l:any)=>l.id===id)?.title||id}
function versionLessonTitle(id:string){const index=planLessons.value.findIndex((lesson:any)=>lesson.id===id);return `${index>=0?'第 '+(index+1)+' 讲 · ':''}${title(id)}`}
async function post(path:string,body:any={}){return api<any>(path,{method:'POST',body:JSON.stringify(body),signal:AbortSignal.timeout(1800000)})}
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';message.value='';try{await fn()}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function loadList(){courses.value=(await api<any[]>('/v1/mooc/courses')).sort((a,b)=>(Date.parse(b.updatedAt)||0)-(Date.parse(a.updatedAt)||0))}
async function refresh(){
 if(!courseId.value)return
 const n=++serial,result=await api<any>('/v1/mooc/courses/'+courseId.value)
 if(n!==serial)return
 data.value=result
 versionTasks.value={};versionReadErrors.value={}
 if(!result.lessons.some((l:any)=>l.id===lessonId.value))lessonId.value=result.lessons[0]?.id||''
 if(!lesson.value?.narrative?.pages.some((p:any)=>p.page_id===pageId.value))pageId.value=lesson.value?.narrative?.pages[0]?.page_id||1
 selectPage();await loadVersionTasks(result,n);if(n!==serial)return;if(poll)clearTimeout(poll)
 if(['planning','running'].includes(result.status))poll=setTimeout(()=>{void refresh().catch(e=>{error.value=e.message})},5000)
}
function selectPage(){script.value=page.value?.script_text||'';purpose.value=page.value?.purpose||'';contentSummary.value=lesson.value?.narrative?.summary||'';selectedKind.value=page.value?.kind||'static';instruction.value=''}
function selectLesson(){pageId.value=lesson.value?.narrative?.pages[0]?.page_id||1;selectPage()}
function selectCourse(){exportUrl.value='';planDraft.value=undefined;void run(refresh)}
function create(){void run(async()=>{const options:any={};if(pages.value)options.pagesPerLesson=pages.value;if(lessonCount.value)options.lessonCount=lessonCount.value;
 const result=await post('/v1/mooc/courses',{request:request.value,background:true,options,sourceCourseIds:sourceIds.value,templateId:templateId.value||null});
 courseId.value=result.id;data.value=result;lessonId.value=result.lessons[0]?.id||'';await loadList();await refresh();message.value='已创建整课任务，方案生成完成后可查看各讲安排。'})}
function launch(phase:string,firstLecture=false){void run(async()=>{await post(`/v1/mooc/courses/${courseId.value}/launch`,{phase,firstLecture});await refresh();message.value=firstLecture?`已提交第一讲完整生成任务，当前${data.value?.requestedLessonCount??0}讲范围保持。`:'已提交课程任务，请查看当前讲次和处理阶段。'})}
function editPlan(){planDraft.value=JSON.parse(JSON.stringify(data.value.plan));planDraft.value.globalRequirementText=(planDraft.value.globalRequirements||[]).join('\n');for(const l of planDraft.value.lessons){l.introduceText=l.introduces.join('、');l.useText=l.uses.join('、');l.exampleText=l.examples.join('\n')}tab.value='plan'}
function split(value:string){return value.split(/[、,，\n]/).map(v=>v.trim()).filter(Boolean)}
function savePlan(){void run(async()=>{const plan=JSON.parse(JSON.stringify(planDraft.value));plan.globalRequirements=plan.globalRequirementText.split('\n').map((v:string)=>v.trim()).filter(Boolean);for(const l of plan.lessons){l.introduces=split(l.introduceText);l.uses=split(l.useText);l.examples=l.exampleText.split('\n').map((v:string)=>v.trim()).filter(Boolean)}
 await post(`/v1/mooc/courses/${courseId.value}/plan`,{revision:data.value.revision,plan});await refresh();await loadList();planDraft.value=undefined;tab.value='lessons';message.value='课程方案已更新，保留原有生成版本。'})}
function render(){void run(async()=>{message.value='正在渲染本页 Manim 预览。';await post(`/v1/mooc/courses/${courseId.value}/preview`,{lessonId:lessonId.value,page:pageId.value});await refresh();message.value='本页动画预览已生成，语音同步结果需在正式视频中检查。'})}
function savePage(){void run(async()=>{await post(`/v1/mooc/courses/${courseId.value}/page`,{lessonId:lessonId.value,page:pageId.value,
 revision:lesson.value.narrative.revision||0,contentSummary:contentSummary.value,pageContent:{script_text:script.value,purpose:purpose.value}});await refresh();message.value='修改要求已保存，正在更新相关内容并重新检查，原版本保留。'})}
function revise(){void run(async()=>{const requested=instruction.value+(selectedKind.value!==page.value.kind?`\n将本页展示方式调整为 ${selectedKind.value==='manim'?'Manim 数学动画':'静态课件'}。`:'');
 await post(`/v1/mooc/courses/${courseId.value}/page`,{lessonId:lessonId.value,page:pageId.value,revision:lesson.value.narrative.revision||0,instruction:requested});
 await refresh();message.value='修改任务已提交，正在检查实际引用并更新相关课件、讲稿和媒体，原版本保留。'})}
function exportCourse(){void run(async()=>{const result=await post(`/v1/mooc/courses/${courseId.value}/export`);exportUrl.value=result.download;await refresh();message.value='整课交付包已通过解压和文件打开检查。'})}
function exportFirstLecture(){void run(async()=>{await post(`/v1/mooc/courses/${courseId.value}/export-first-lecture`);await refresh();message.value='第一讲交付包已通过实际解压和文件打开检查。'})}
onMounted(()=>{void run(async()=>{await loadList();sources.value=(await api<any[]>('/v1/studio/courses')).filter(l=>['owner','editor'].includes(l.role));templates.value=await api<any[]>('/v1/studio/templates');courseId.value=courses.value[0]?.id||'';await refresh()})})
onUnmounted(()=>{serial++;if(poll)clearTimeout(poll)})
</script>
<template>
 <div class="mooc-studio">
  <div class="heading"><div><h1>整课生成与 Manim</h1><p>用一份课程方案组织各讲课件、讲稿、教学动画和课程视频。</p></div><a href="#/studio">单讲课程工作区</a></div>
  <p v-if="error" class="notice error" role="alert">{{error}}</p><p v-if="message" class="notice" role="status">{{message}}</p>
  <section class="panel"><h2>创建整门课程</h2><label>课程要求<textarea v-model="request" rows="3" maxlength="6000" placeholder="例如：面向大一学生、每讲约15分钟的人工智能入门课，用动画解释计算过程。"/></label>
   <div class="grid"><label>讲数（可留空，按课程要求识别）<input v-model.number="lessonCount" type="number" min="1" max="12"></label><label>每讲页数（可留空，由教学规划安排）<input v-model.number="pages" type="number" min="1" max="30" placeholder="按内容和目标时长安排"></label><label>讲者素材模板<select v-model="templateId" aria-label="讲者素材模板"><option value="">内容先生成，讲者素材可稍后提供</option><option v-for="t in templates" :key="t.id" :value="t.id">{{t.name}}</option></select></label></div>
   <details><summary>参考已有课程资料</summary><label v-for="s in sources" :key="s.id"><input v-model="sourceIds" type="checkbox" :value="s.id"> {{s.name}}</label><p v-if="!sourceIds.length">系统检索并读取可引用的公开教学材料，按各讲检查实际来源覆盖。</p></details>
   <button :disabled="busy||!request.trim()" @click="create">生成整课方案</button>
  </section>
  <section class="panel"><label>我的整课任务<select v-model="courseId" aria-label="我的整课任务" :disabled="busy" @change="selectCourse"><option value="">选择课程</option><option v-for="c in courses" :key="c.id" :value="c.id">{{c.plan.title}} · {{names[c.status]||c.status}}</option></select></label></section>
  <template v-if="data">
   <section class="panel"><div class="inline"><h2>{{data.plan.title}}</h2><span class="tag">{{names[data.status]||data.status}}</span><span>方案版本 {{data.revision}}</span></div><p>{{data.plan.audience}} · 要求 {{data.requestedLessonCount}} 讲 · 内容通过检查 {{data.contentCount}} 讲 · 成片通过检查 {{data.completedCount}} 讲</p><p v-if="data.currentStep">当前：{{data.currentLesson?title(data.currentLesson)+' · ':''}}{{data.currentStep}}</p><p v-if="data.error" class="error">{{data.error.message}}</p>
    <div class="inline"><button :disabled="busy||['planning','running'].includes(data.status)||data.lessons.length!==data.requestedLessonCount||data.plan.lessons[0]?.minutes!==15" @click="launch('all',true)">先完整生成第一讲</button><button :disabled="busy||['planning','running'].includes(data.status)" @click="launch('content')">生成各讲课件与讲稿</button><button :disabled="busy||['planning','running'].includes(data.status)" @click="launch('all')">生成完整课程视频</button><button :disabled="busy||['planning','running'].includes(data.status)||data.contentCount!==data.lessons.length" @click="launch('media')">继续或更新媒体</button><button :disabled="busy||['planning','running'].includes(data.status)" @click="editPlan">编辑整课方案</button><button :disabled="busy" @click="run(refresh)">刷新</button></div>
   </section>
   <section class="panel"><h2>第一讲 · 8项功能验收</h2><p>本表记录第一讲的要求值和实际测量值。跨讲及整课检查在下方单独显示。</p><div class="check-list"><article v-for="row in firstFeatureRows" :key="row.id"><strong>{{row.id}} · {{row.title}} · {{checkNames[row.status]||row.status}}</strong><p>要求：{{row.target}}</p><p>实测：{{row.summary}}</p><p v-for="(issue,index) in row.issues||[]" :key="index" class="error">{{issue.message||issue}}</p><details v-if="row.actual"><summary>查看实际测量与文件记录</summary><pre>{{JSON.stringify({requirements:row.requirements,actual:row.actual,artifacts:row.artifacts},null,2)}}</pre></details></article></div><button :disabled="busy||['planning','running'].includes(data.status)||!firstExportReady" @click="exportFirstLecture">生成第一讲完整交付包</button><a v-if="data.firstLectureExport?.download" :href="data.firstLectureExport.download">下载第一讲文件</a><a v-if="data.firstLectureExport?.inspection" :href="data.firstLectureExport.inspection" target="_blank" rel="noopener">查看解压与文件检查</a><a v-if="data.firstLectureExport?.acceptanceReport" :href="data.firstLectureExport.acceptanceReport" target="_blank" rel="noopener">查看8项验收记录</a></section>
   <section v-if="tab==='plan'&&planDraft" class="panel"><h2>编辑整课方案</h2><label>教学对象<input v-model="planDraft.audience" maxlength="500"></label><label>每讲都适用的教学要求（每行一条）<textarea v-model="planDraft.globalRequirementText" rows="3"/></label><h3>统一术语</h3><article v-for="(g,index) in planDraft.glossary" :key="index"><div class="grid"><label>术语<input v-model="g.term"></label><label>定义<input v-model="g.definition"></label><label>符号<input v-model="g.symbol"></label></div></article>
    <article v-for="(l,index) in planDraft.lessons" :key="l.id"><h3>第 {{index+1}} 讲</h3><div class="grid"><label>标题<input v-model="l.title"></label><label>目标时长（分钟）<input v-model.number="l.minutes" type="number" min="1" max="180"></label></div><label>教学目标<textarea v-model="l.objective" rows="2"/></label><label>首次介绍的概念（顿号或逗号分隔）<input v-model="l.introduceText"></label><label>沿用概念<input v-model="l.useText"></label><div class="inline"><span>前置讲次：</span><label v-for="previous in planDraft.lessons.slice(0,index)" :key="previous.id"><input v-model="l.dependsOn" type="checkbox" :value="previous.id">{{previous.title}}</label></div><label>案例（每行一个）<textarea v-model="l.exampleText" rows="2"/></label><label>本讲要求<textarea v-model="l.requirements" rows="2"/></label></article>
    <button :disabled="busy" @click="savePlan">保存课程方案</button><button @click="tab='lessons'">返回各讲内容</button>
   </section>
   <div v-else class="lesson-layout"><aside class="panel lesson-list"><h2>课程目录</h2><button v-for="(l,index) in data.lessons" :key="l.id" :class="{active:lessonId===l.id}" @click="lessonId=l.id;selectLesson()"><strong>第 {{index+1}} 讲 {{l.spec.title}}</strong><span>{{names[l.task?.status||l.status]||l.status}}</span><span v-if="l.finalDeliveryWithUserKnownLipLimitation===true">成片检查已完成，保留用户已知口形限制</span></button></aside>
    <section v-if="lesson" class="panel lesson-content"><h2>{{lesson.spec.title}}</h2><p>{{lesson.spec.objective}}</p><p>首次介绍：{{lesson.spec.introduces.join('、')||'无'}} · 沿用：{{lesson.spec.uses.join('、')||'无'}}</p><p v-if="lesson.spec.dependsOn.length">前置内容：{{lesson.spec.dependsOn.map(title).join('、')}}</p><a v-if="lesson.taskId" :href="`#/task?id=${lesson.taskId}`">查看本讲生成任务与讲者素材</a>
     <p v-if="lesson.contentBuildProgress&&!lesson.contentAccepted&&lesson.contentBuildProgress.phase==='checking_outline'">正在审查本讲目标、教学顺序和案例安排；通过后逐页生成课件与讲稿。</p>
     <p v-else-if="lesson.contentBuildProgress&&!lesson.contentAccepted">正在编排本讲教学内容：{{lesson.contentBuildProgress.generatedUnits}} / {{lesson.contentBuildProgress.plannedUnits}} 页，当前第 {{lesson.contentBuildProgress.currentPage||1}} 页。生成后执行内容与实际画面审查。</p>
     <p v-else-if="!lesson.narrative">本讲课件与讲稿尚未生成。</p>
     <template v-if="lesson.narrative"><label>页面<select v-model.number="pageId" aria-label="教学页面" @change="selectPage"><option v-for="p in lesson.narrative.pages" :key="p.page_id" :value="p.page_id">第 {{p.page_id}} 页 · {{p.purpose}}</option></select></label>
      <CourseReview aria-label="课件复核与讲台布局" v-if="page" :key="[courseId,lessonId,pageId].join('/')" :course-id="courseId" :lesson-id="lessonId" :page-id="pageId" :lesson="lesson" @refresh="refresh" />
      <template v-if="page"><div class="inline"><span class="tag">{{page.kind==='manim'?'Manim 数学动画':'静态课件'}}</span><button :disabled="busy||['planning','running'].includes(data.status)||page.kind!=='manim'" @click="render">渲染本页动画预览</button></div><video v-if="preview?.video" :src="preview.video" controls preload="metadata"/><p v-if="preview">预览为未配音的教学过程，正式音画同步以课程视频为准。</p><a v-if="preview" :href="preview.source">下载本页 Manim 源文件</a>
       <label>页面教学目的<textarea v-model="purpose" rows="2"/></label><label>逐页口述讲稿<textarea v-model="script" rows="10"/></label><label>本讲内容摘要<textarea v-model="contentSummary" rows="3" maxlength="4000"/></label><p>后续讲次读取实际相关讲稿、对象、论述和引用位置。修改教学含义后，系统重新检查引用该内容的讲次。</p><button :disabled="busy||['planning','running'].includes(data.status)" @click="savePage">保存讲稿与教学目的</button>
       <template v-if="page.scene"><h3>动画步骤</h3><ol><li v-for="step in page.scene.steps" :key="step.id">{{step.cue}}</li></ol><details v-if="page.scene.schemaVersion===2"><summary>当前教学对象与数值</summary><article v-for="object in page.visualObjects" :key="object.id"><strong>{{object.id}}</strong><p>{{object.description}}</p><p v-if="object.expectedLabels?.length">标签：{{object.expectedLabels.join('、')}}</p><p v-for="(value,key) in object.semanticValues" :key="key">{{key}}：{{typeof value==='object'?JSON.stringify(value):value}}</p></article></details><details v-else><summary>当前数学参数</summary><p v-for="(v,k) in page.scene.parameters" :key="k">{{parameterNames[String(k)]||k}}：{{String(k)==='changedWeight'?Number(v)+1:Array.isArray(v)?v.join('、'):v}}</p></details></template>
       <h3>修改本页</h3><label>展示方式<select v-model="selectedKind" aria-label="页面展示方式"><option value="static">静态课件</option><option value="manim">Manim 数学动画</option></select></label><label>修改要求<textarea v-model="instruction" rows="3" placeholder="例如：将第一个权重从0.5改为1，同时更新计算结果和讲稿。"/></label><button :disabled="busy||['planning','running'].includes(data.status)||(!instruction.trim()&&selectedKind===page.kind)" @click="revise">按要求修改本页</button>
      </template><details><summary>本讲概念的实际内容位置</summary><p>{{lesson.narrative.summary}}</p><blockquote v-for="(r,index) in lesson.narrative.conceptReferences" :key="index">{{r.concept}} · 第 {{r.page}} 页：{{r.quote}}</blockquote></details>
     </template>
     <div v-for="(speech,language) in lesson.task?.outputs?.s3?.languages||{}" :key="'audio-'+language"><h3>{{language}} 实际配音</h3><audio :src="speech.fullAudio" controls preload="metadata"/><p v-if="speech.durationSeconds">实际时长：{{(speech.durationSeconds/60).toFixed(2)}} 分钟</p><a :href="speech.fullAudio" download>下载配音音频</a></div>
     <div v-for="(out,language) in lesson.task?.outputs?.s5?.languages||{}" :key="language"><h3>{{language}} 课程视频</h3><video :src="out.video" controls preload="metadata"/><div class="inline"><a :href="out.coursePptx">下载课件</a><a :href="out.lectureScript">下载讲稿</a><a :href="out.srt">下载字幕</a></div></div>
    </section>
   </div>
   <section class="panel"><h2>逐项验收</h2><p>生成文件和接口检查不计为教学内容通过。每项显示实际检查状态；未检查、旧版本和受阻塞项目均不计为通过。</p><div class="check-list"><article v-for="check in acceptanceRows" :key="check.id"><strong>{{check.id}} · {{check.title}}</strong><p>整课：{{checkNames[check.status]||check.status}} · 逐讲通过：{{check.passedLectures}} / {{data.requestedLessonCount}}</p><p v-for="item in check.lectures" :key="item.lesson">{{item.lesson}}：{{checkNames[item.record.status]||item.record.status}}<span v-for="(issue,index) in item.record.issues||[]" :key="index"> · {{issue.message||issue}}</span></p></article></div></section>
   <section v-if="revisionRows.length||retainedVersionRows.length||data.operationValidations?.length" class="panel revision-history"><h2>修改与版本记录</h2><p>可查看修改前版本、候选状态和已生成文件；原主版本仍保留在课程目录。</p>
    <article v-for="revision in revisionRows" :key="revision.key" class="revision-entry"><div class="inline"><strong>{{revision.kindLabel}} · {{versionLessonTitle(revision.lessonId)}}</strong><span class="tag">{{revision.statusLabel}}</span></div><p>第 {{revision.selectedPage||revision.page}} 页<span v-if="revision.changedPages?.length"> · 实际修改页面：{{revision.changedPages.join('、')}}</span></p><p v-if="revision.affectedLessons?.length">关联讲次：{{revision.affectedLessons.map(title).join('、')}}</p>
     <div class="inline"><a v-if="revision.beforeTaskId" :href="`#/task?id=${revision.beforeTaskId}`">查看修改前版本</a><a v-if="revision.afterTaskId" :href="`#/task?id=${revision.afterTaskId}`">查看修改后版本</a></div><p v-if="revision.readError" class="error">{{revision.readError}}</p>
     <div v-for="(out,language) in revision.outputs" :key="String(language)" class="inline revision-file-links"><span>{{versionLanguageNames[String(language)]||language}}</span><a v-if="out.coursePptx" :href="out.coursePptx" download>下载课件</a><a v-if="out.video" :href="out.video" target="_blank" rel="noopener">打开视频</a><a v-if="out.lectureScript" :href="out.lectureScript" download>下载讲稿</a><a v-if="out.srt" :href="out.srt" download>下载字幕</a></div><p v-if="!revision.readError&&!Object.keys(revision.outputs).length">本版本的课件和视频尚不可用。</p>
    </article>
    <details v-if="retainedVersionRows.length"><summary>保留的主版本（{{retainedVersionRows.length}}）</summary><article v-for="version in retainedVersionRows" :key="version.taskId" class="retained-version"><strong>{{versionLessonTitle(version.lessonId)}} · {{version.statusLabel}}</strong><div class="inline"><a :href="`#/task?id=${version.taskId}`">查看保留版本</a></div><p v-if="version.readError" class="error">{{version.readError}}</p><div v-for="(out,language) in version.outputs" :key="String(language)" class="inline"><span>{{versionLanguageNames[String(language)]||language}}</span><a v-if="out.coursePptx" :href="out.coursePptx" download>下载课件</a><a v-if="out.video" :href="out.video" target="_blank" rel="noopener">打开视频</a></div></article></details>
    <article v-for="record in data.operationValidations||[]" :key="record.id"><p>{{editKindNames[record.kind]||'修改'}}：{{record.status==='passed_actual_operation_checks'?'实际修改检查通过':versionStatus(record.status)}}，保留复用 {{record.reusedMediaCount}} 项未变化结果。</p><p>实际修改：{{record.changedPages.map((p:any)=>`${p.lesson} 第${p.page}页`).join('、')||'统一定义与引用记录'}}</p><a :href="record.reviewUrl">查看逐页修改与复用记录</a></article>
   </section>
   <section class="panel"><h2>整课交付</h2><p>人工内容复核：{{data.teacherAcceptance==='accepted'?'已记录人工验收':'尚未记录'}}。自动检查结果单独显示在上方；配音音频、动画源码和实际片段随课程一起导出。</p><button :disabled="busy||data.lessons.length!==data.requestedLessonCount||data.completedCount!==data.lessons.length||Object.values(data.acceptance.checks).some((c:any)=>c.id!=='Q20'&&c.status!=='passed')" @click="exportCourse">生成整课交付包</button><a v-if="exportUrl||data.export?.download" :href="exportUrl||data.export.download">下载整课文件</a><a v-if="data.export?.inspection" :href="data.export.inspection" target="_blank" rel="noopener">查看交付文件检查</a><a v-if="data.export?.acceptanceReport" :href="data.export.acceptanceReport" target="_blank" rel="noopener">查看课程审阅记录</a></section>
  </template>
 </div>
</template>
<style scoped>
.mooc-studio{max-width:1280px;margin:auto;color:#141e27;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Noto Sans CJK SC",sans-serif}
.panel{padding:24px;margin:18px 0;background:#fff;border:1px solid #e5e3dc;border-radius:16px;box-shadow:0 1px 2px rgba(15,23,42,.03),0 8px 24px rgba(15,23,42,.04)}
.mooc-studio h2{font-size:19px;font-weight:700;letter-spacing:-.015em;color:#141e27;margin:0 0 12px}
.mooc-studio h3{font-size:15.5px;font-weight:650;color:#1c2b38;margin:14px 0 8px}
.mooc-studio p,.mooc-studio li{font-size:13.5px;line-height:1.75;color:#415260;overflow-wrap:anywhere}
.mooc-studio label{display:block;font-size:13px;font-weight:550;color:#3d4d5b;margin:12px 0}
.mooc-studio input:not([type=checkbox]),.mooc-studio select,.mooc-studio textarea{
  display:block;width:100%;box-sizing:border-box;padding:10px 12px;margin-top:6px;border:1px solid #d4d1c8;border-radius:10px;
  font:inherit;font-size:14px;color:#141e27;background:#fff;transition:border-color .15s ease,box-shadow .15s ease
}
.mooc-studio input:not([type=checkbox]):focus,.mooc-studio select:focus,.mooc-studio textarea:focus{outline:none;border-color:#0f5c4e;box-shadow:0 0 0 3px rgba(15,92,78,.13)}
.mooc-studio button,.mooc-studio a{font:inherit;font-size:13.5px;color:#0f5c4e;text-decoration:none}
.mooc-studio a:hover{text-decoration:underline}
.mooc-studio button{
  padding:9px 15px;margin:4px 6px 4px 0;border:1px solid #d4d1c8;border-radius:10px;background:#fff;color:#141e27;
  font-weight:550;cursor:pointer;transition:all .16s ease
}
.mooc-studio button:hover:not(:disabled){border-color:#0f5c4e;background:#ebf5f2;color:#0f5c4e}
.mooc-studio button:disabled{opacity:.48;cursor:not-allowed}
.grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}
.inline{display:flex;align-items:center;flex-wrap:wrap;gap:10px}.inline label{margin:4px}
.notice{padding:12px 16px;background:#ebf5f2;color:#0f5c4e;border:1px solid #b7ddd3;border-radius:12px;overflow-wrap:anywhere}
.error{color:#b43b2a;background:#fdf2f0;border:1px solid #f0c7c0}
.tag{padding:4px 11px;border-radius:999px;background:#f2f1ec;color:#334756;border:1px solid #e5e3dc;font-size:12px;font-weight:600}
.lesson-layout{display:grid;grid-template-columns:270px 1fr;gap:20px;align-items:start}
.lesson-list button{display:block;text-align:left;width:100%;box-sizing:border-box;padding:13px 14px;margin:0 0 8px;border-radius:12px}
.lesson-list button.active{background:#0f5c4e;color:#fff;border-color:#0f5c4e;box-shadow:0 4px 12px rgba(15,92,78,.22)}
.lesson-list button.active span{color:rgba(255,255,255,.82)}
.lesson-list button span{display:block;font-size:12px;color:#5c6b77;margin-top:5px}
.lesson-content{min-width:0}
.mooc-studio video{display:block;width:100%;max-height:650px;background:#0e1720;border-radius:12px;margin:14px 0}
article{padding:14px 0;border-bottom:1px solid #ebe9e2}
blockquote{font-size:13px;line-height:1.75;padding:12px 16px;background:#fafaf7;border-left:3px solid #0f5c4e;border-radius:0 10px 10px 0;overflow-wrap:anywhere;margin:10px 0}
summary{cursor:pointer;font-size:13.5px;font-weight:600;color:#1c2b38;padding:8px 0}
.mooc-studio audio{display:block;width:100%;margin:14px 0}
.mooc-studio pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;line-height:1.65;background:#fafaf7;border:1px solid #e5e3dc;padding:14px;border-radius:10px}
.risk-panel{margin:20px 0;padding:16px;border:1px solid #e5e3dc;border-radius:12px;background:#fafaf7}
.risk-card img{display:block;width:240px;max-width:100%;border-radius:8px}
.risk-card.P0{border-left:4px solid #b43b2a;padding-left:12px}.risk-card.P1{border-left:4px solid #b45309;padding-left:12px}
@media(max-width:850px){.lesson-layout{grid-template-columns:1fr}.grid{grid-template-columns:1fr}.panel{padding:16px}.lesson-list{display:flex;flex-wrap:wrap;gap:6px}.lesson-list h2{width:100%}.lesson-list button{width:auto;max-width:100%;margin:2px}}
</style>