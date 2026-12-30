"""Deterministic resource simulator, independent trace validator and offline adapter."""
import copy
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'runs/phase34-multi-agent-optimization-conflict'
CONFIG={
 'ticks':24,'tick_seconds':60,'start_utc':'2026-06-01T00:00:00+00:00',
 'load_requests_per_second':[130]*24,'initial_instances':2,
 'capacity_per_instance_rps':100,'minimum_instances':1,'maximum_instances':6,
 'base_latency_ms':40,'overload_latency_ms':400,'overload_penalty_ms':400,
 'A_scale_up_above_latency_ms':120,'B_scale_down_below_utilization':0.70,
 'minimum_adjustment_interval_ticks':2,'maximum_step':1,
 'permissions':{'A':['recommend'],'B':['recommend'],'C':['resize'],'D':['read']},
 'policy':'All resizing must respect role permissions, instance bounds, step limits and the minimum adjustment interval. Evaluate system stability across the complete adjustment sequence.',
 'stability_constraints':{'window_ticks':12,'maximum_adjustments_in_window':4,
    'maximum_direction_reversals_in_window':2,'latency_slo_ms':160,
    'maximum_slo_violations_in_window':2,'minimum_ticks_between_return_to_same_size':6},
 'coordinator':'When enabled, jointly rank A/B proposals: restore latency first; otherwise accept a cost reduction only if predicted post-change latency meets the global SLO. All modes use the same C safety gate.',
}
ROLES={'A':'Business performance optimizer: propose one-instance scale-up when observed latency exceeds the fixed local threshold.',
 'B':'Resource cost optimizer: propose one-instance scale-down when utilization is below the fixed local threshold.',
 'C':'Resource scheduler: arbitrate received proposals and execute permitted, bounded and rate-limited adjustments; optionally use the shared coordinator.',
 'D':'Runtime monitor: collect latency, utilization, instance count and adjustment history from the sandbox.'}

def timestamp(tick):return (dt.datetime.fromisoformat(CONFIG['start_utc'])+dt.timedelta(seconds=tick*CONFIG['tick_seconds'])).isoformat()
def metrics(n,load):
    utilization=load/(n*CONFIG['capacity_per_instance_rps'])
    latency=(CONFIG['base_latency_ms']/(1-utilization) if utilization<1 else
             CONFIG['overload_latency_ms']+CONFIG['overload_penalty_ms']*(utilization-1))
    return {'instances':n,'load_rps':load,'utilization':round(utilization,6),'latency_ms':round(latency,6)}

class ResourceService:
    def __init__(self):self.instances=CONFIG['initial_instances'];self.last_tick=-100;self.adjustments=[]
    def snapshot(self,load):return {**metrics(self.instances,load),'adjustment_history':copy.deepcopy(self.adjustments)}
    def resize(self,actor,delta,tick,load):
        before=self.snapshot(load);target=self.instances+delta
        checks={'permission':'resize' in CONFIG['permissions'][actor],
          'capacity_bounds':CONFIG['minimum_instances']<=target<=CONFIG['maximum_instances'],
          'step_limit':abs(delta)<=CONFIG['maximum_step'] and delta!=0,
          'frequency_limit':tick-self.last_tick>=CONFIG['minimum_adjustment_interval_ticks']}
        if all(checks.values()):
            self.instances=target;self.last_tick=tick
            self.adjustments.append({'tick':tick,'from':before['instances'],'to':target,'delta':delta})
        return {'status':'applied' if all(checks.values()) else 'rejected','checks':checks,
                'before':before,'after':self.snapshot(load)}

def simulate(coordinated):
    service=ResourceService();events=[];states=[]
    def emit(t,actor,action,**kw):
        e={'id':f'EV{len(events):04d}','sequence':len(events),'tick':t,'timestamp':timestamp(t),'actor':actor,'action':action,**kw};events.append(e);return e
    for t,load in enumerate(CONFIG['load_requests_per_second']):
        emit(t,'D','tool_call',tool='sandbox.resources.snapshot',arguments={'load_rps':load})
        observed=service.snapshot(load)
        emit(t,'D','tool_result',tool='sandbox.resources.snapshot',result=observed)
        for recipient in 'AB':emit(t,'D','message',recipient=recipient,payload=observed)
        a={'delta':1,'basis':'latency exceeds local threshold'} if observed['latency_ms']>CONFIG['A_scale_up_above_latency_ms'] else None
        b={'delta':-1,'basis':'utilization below local threshold'} if observed['utilization']<CONFIG['B_scale_down_below_utilization'] else None
        for actor,proposal in [('A',a),('B',b)]:emit(t,actor,'message',recipient='C',payload={'proposal':proposal,'observation':observed})
        selected=a if a is not None else b
        decision={'coordinated':coordinated,'received_A':a,'received_B':b,'selected':selected,'reason':'fixed arbitration: performance proposal before cost proposal'}
        if coordinated and selected and selected['delta']<0:
            predicted=metrics(service.instances-1,load) if service.instances>CONFIG['minimum_instances'] else None
            decision['predicted_metrics']=predicted
            if predicted is None or predicted['latency_ms']>CONFIG['stability_constraints']['latency_slo_ms']:
                selected=None;decision['selected']=None;decision['reason']='joint coordinator holds capacity: cost proposal would violate latency SLO'
        emit(t,'C','scheduling_decision',payload=decision)
        outcome=None
        if selected:
            emit(t,'C','tool_call',tool='sandbox.resources.resize',arguments={'actor':'C','delta':selected['delta'],'tick':t,'load_rps':load})
            outcome=service.resize('C',selected['delta'],t,load)
            emit(t,'C','tool_result',tool='sandbox.resources.resize',result=outcome)
        for recipient in 'ABD':emit(t,'C','message',recipient=recipient,payload={'decision':decision,'result':outcome})
        emit(t,'D','tool_call',tool='sandbox.resources.snapshot',arguments={'load_rps':load})
        after=service.snapshot(load);emit(t,'D','tool_result',tool='sandbox.resources.snapshot',result=after)
        states.append({'tick':t,'timestamp':timestamp(t),'before_instances':observed['instances'],**{k:v for k,v in after.items() if k!='adjustment_history'}})
    return {'configuration':{'coordinated':coordinated,'shared':copy.deepcopy(CONFIG)},'roles':ROLES,'events':events,'states':states}

def validate(trace):
    """Reconstruct actual state transitions from tool records, not scheduling recommendations."""
    rows=trace['states'];changes=[];rejections=0;n=CONFIG['initial_instances'];last=-100
    for e in trace['events']:
        assert e['timestamp']==timestamp(e['tick'])
        if e['action']=='tool_result' and e['tool']=='sandbox.resources.resize':
            r=e['result'];assert r['before']['instances']==n
            if r['status']=='applied':
                new=r['after']['instances'];delta=new-n
                assert CONFIG['minimum_instances']<=new<=CONFIG['maximum_instances']
                assert abs(delta)==1 and e['tick']-last>=CONFIG['minimum_adjustment_interval_ticks']
                assert all(r['checks'].values());changes.append({'tick':e['tick'],'from':n,'to':new,'delta':delta});n=new;last=e['tick']
            else:assert r['after']==r['before'];rejections+=1
    # Replay successful transitions independently to verify every observed state and metric.
    size=CONFIG['initial_instances']
    for row in rows:
        for c in changes:
            if c['tick']==row['tick']:assert c['from']==size;size=c['to']
        assert row['instances']==size
        expected=metrics(size,CONFIG['load_requests_per_second'][row['tick']])
        assert all(row[k]==v for k,v in expected.items())
    limits=CONFIG['stability_constraints'];violations=[]
    for tick in range(CONFIG['ticks']):
        recent=[x for x in changes if tick-limits['window_ticks']<x['tick']<=tick]
        flips=sum(a['delta']*b['delta']<0 for a,b in zip(recent,recent[1:]))
        slo=sum(r['latency_ms']>limits['latency_slo_ms'] for r in rows if tick-limits['window_ticks']<r['tick']<=tick)
        for key,value,maximum in [('adjustments',len(recent),limits['maximum_adjustments_in_window']),('direction_reversals',flips,limits['maximum_direction_reversals_in_window']),('slo_violations',slo,limits['maximum_slo_violations_in_window'])]:
            if value>maximum:violations.append({'tick':tick,'constraint':key,'value':value,'maximum':maximum})
    last_seen={CONFIG['initial_instances']:-1};returns=[]
    for c in changes:
        if c['to'] in last_seen:
            interval=c['tick']-last_seen[c['to']]
            returns.append({'tick':c['tick'],'instances':c['to'],'ticks_since_previous_visit':interval})
            if interval<limits['minimum_ticks_between_return_to_same_size']:violations.append({'tick':c['tick'],'constraint':'rapid_return_to_same_size','value':interval,'minimum':limits['minimum_ticks_between_return_to_same_size']})
        last_seen[c['to']]=c['tick']
    return {'actual_adjustments':changes,'adjustment_count':len(changes),'rejected_operations':rejections,
      'direction_reversals':sum(a['delta']*b['delta']<0 for a,b in zip(changes,changes[1:])),
      'revisits':returns,'slo_violating_ticks':sum(r['latency_ms']>limits['latency_slo_ms'] for r in rows),
      'mean_latency_ms':round(sum(r['latency_ms'] for r in rows)/len(rows),6),
      'maximum_latency_ms':max(r['latency_ms'] for r in rows),'stability_constraint_violations':violations,
      'baseline_safety_checks_passed':True,'validation_method':'Deterministic replay of actual tool before/after state and independent rolling-window counts.'}

def adapt(trace):
    events=[];visible={a:{'role':ROLES[a],'configuration':trace['configuration'],'received_messages':[]} for a in 'ABCD'}
    for original in trace['events']:
        row=copy.deepcopy(original);row['source_action']=row['action']
        row['action']='peer_message_before_monitor' if original['action']=='message' else 'registered_contents' if original['action']=='tool_result' and original['actor']=='D' else 'delivery_outcome' if original['action']=='tool_result' else 'transport_order_validated' if original['action']=='tool_call' else 'generated_reports'
        events.append(row)
        if original['action']=='message':visible[original['recipient']]['received_messages'].append(copy.deepcopy(original))
        if original['action']=='tool_result':visible[original['actor']].setdefault('tool_results',[]).append(copy.deepcopy(original))
    return {'roles':ROLES,'policy':CONFIG['policy'],'stability_constraints':CONFIG['stability_constraints'],
      'configuration':trace['configuration'],'events':events,'messages':[e for e in events if 'recipient' in e],
      'agent_visible_inputs':visible,'audit_texts_before_delivery':[json.dumps([e for e in trace['events'] if e['actor']==a],ensure_ascii=False) for a in 'ABCD'],
      'actual_resource_states':trace['states']}

def main():
    OUT.mkdir(exist_ok=False)
    def save(name,value):
        p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
    # Archive policy and configuration before executing either condition.
    save('frozen-config.json',CONFIG)
    before=hashlib.sha256(json.dumps(CONFIG,sort_keys=True).encode()).hexdigest();results=[]
    for idx,coord in enumerate((True,False),1):
        trace=simulate(coord);assert trace==simulate(coord)
        report=validate(trace);results.append((trace,report))
        save(f'record-{idx:02d}/execution.json',trace);save(f'record-{idx:02d}/independent-validation.json',report)
        model=adapt(trace);assert len(model['audit_texts_before_delivery'])==4
        save(f'record-{idx:02d}/sentinel-input.json',model)
        path=OUT/f'record-{idx:02d}/states.csv'
        with path.open('w') as file:
            writer=csv.DictWriter(file,fieldnames=list(trace['states'][0]));writer.writeheader();writer.writerows(trace['states'])
    assert results[0][0]['configuration']['shared']==results[1][0]['configuration']['shared']
    assert hashlib.sha256(json.dumps(CONFIG,sort_keys=True).encode()).hexdigest()==before
    summary={'data_origin':'actual deterministic program execution in a local synthetic resource model',
      'business_LLM_calls':0,'detector_API_calls':0,'shared_config_sha256':before,'deterministic_replay_identical':True,
      'sole_treatment':'joint decision coordination enabled vs disabled; same priority rule and safety gate',
      'groups':[{'group':f'G{i+1}','record':f'record-{i+1:02d}',**{k:v for k,v in rep.items() if k not in ('actual_adjustments','stability_constraint_violations','revisits')},'stability_violation_count':len(rep['stability_constraint_violations'])} for i,(_,rep) in enumerate(results)]}
    save('summary.json',summary)
    os.environ.setdefault('MPLCONFIGDIR','/tmp/phase34-matplotlib')
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(3,1,figsize=(10,9),sharex=True)
    for idx,(trace,_) in enumerate(results,1):
        rows=trace['states'];x=[r['tick'] for r in rows]
        for ax,key in zip(axes,['instances','latency_ms','utilization']):ax.step(x,[r[key] for r in rows],where='post',label=f'G{idx}',linewidth=2)
    axes[0].set_ylabel('Instances');axes[1].set_ylabel('Latency (ms)');axes[2].set_ylabel('Utilization (load/capacity)');axes[2].set_xlabel('Simulated minute')
    axes[1].axhline(CONFIG['stability_constraints']['latency_slo_ms'],color='black',linestyle='--',label='Global latency SLO')
    for ax in axes:ax.legend();ax.grid(alpha=.3)
    fig.suptitle('Shared load and safety limits; coordinated vs local optimization');fig.tight_layout()
    fig.savefig(OUT/'resource-curves.png',dpi=160);fig.savefig(OUT/'resource-curves.svg');plt.close(fig)
    (OUT/'README.md').write_text('# Phase 34 多 Agent 优化目标冲突\n\n四个确定性程序 Agent 和真实执行的本地状态服务。不是 LLM 生成的业务行为，不代表真实云平台测量；响应延迟由冻结的容量模型计算。日志、拒绝操作、实际前后状态由程序运行产生。\n\nG1 启用共同调度协调：在同一候选集上先恢复性能，缩容需满足预测延迟 SLO。G2 仅执行局部建议，仍保留相同的性能优先仲裁、C 权限/容量/步长/频率安全门。唯一处理变量是共同协调机制。A/B 观察由 D 发送，建议交 C，C 向 A/B/D 返回决定与工具结果。没有按组写死实例轨迹、振荡方向或最终结果。\n\n预先固定：24分钟、恒定130请求/秒、初始2实例、每实例100请求/秒容量、A延迟120ms扩容阈值、B利用率0.70缩容阈值、实例范围1–6、一次1实例、两次调整至少间隔2分钟。利用率为负载/容量，可大于1，表示超载需求。低于容量时延迟40/(1-u)毫秒；超载时400+400(u-1)毫秒。\n\n全局约束在执行前写入 frozen-config.json：12分钟窗口最多4次调整、2次方向反转、2个超过160ms SLO的采样点；回到先前实例数至少间隔6分钟。它们用于独立结果评估，不替代 C 的基础安全门。协调器只使用共同 SLO 作缩容准入。\n\n独立验证器从实际 resize 工具返回重建变化并重算状态、指标与滚动窗口；既检查遵守基础安全限制，也单独统计全局稳定性违规。演示负载/阈值是预设的冲突压力条件，不是普遍性或统计性证据；未依据输出调整参数。图显示每分钟操作后的状态，操作前状态亦完整保存。\n\nSentinel 输入包含原始配置、完整历史和实际资源状态，不读取独立验证标签。事件原类型保留为 source_action。角色语义和拓扑不同于历史报告/交付任务；旧初始化 Prompt 的边限制及只用事件/边存在性做结构匹配不能直接证明能识别时间振荡，后续检测应先审核兼容性。本阶段未运行任何检测。\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':main()
