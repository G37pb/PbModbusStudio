"""Chinese presentation only. Internal monitor enums and data are never modified."""
import csv
import io
import re
from datetime import datetime
from core.modbus_rtu import EXCEPTIONS

DIRECTIONS = {'':'全部方向','request':'请求帧','response':'应答帧','exception':'异常应答','ambiguous':'方向歧义','orphan':'孤立应答','unknown':'未知帧'}
STATUSES = {'':'全部状态','awaiting':'等待观测应答','observed':'已观测到应答','observed ambiguous':'已捕获，方向存在歧义','exception':'Modbus异常应答','broadcast':'广播，不等待应答','not observed':'未观测到应答','stopped':'已停止监听','disconnected':'连接已断开','tracking capacity exceeded':'超出事务跟踪上限'}
CRC_STATES = {'OK':'校验通过','BAD':'校验错误','UNVERIFIED':'未验证'}
REASONS = {
 'CRC valid but unsupported or malformed structure':'CRC通过，但功能不支持或报文结构不合法',
 'Multiple possible requests or indistinguishable delayed response':'存在多个候选请求，或无法区分迟到应答',
 'Context suggests response; echo/repeated request cannot be excluded':'上下文疑似应答，但不能排除回波或重复请求',
 'Late response; prior request exceeded observation window; association not certain':'捕获疑似迟到应答；先前请求已超出观测窗口，无法确定关联',
 'No response expected; read broadcasts are nonstandard':'广播不等待应答；读取类广播不是标准用法',
 'No response expected':'广播不等待应答',
 'Tentative request; request and response are structurally identical/ambiguous':'暂按候选请求跟踪；请求与应答结构相同或存在歧义',
 'No unique observed request; register address unknown':'未捕获唯一对应请求，无法确定寄存器地址',
 'Noise or damaged prefix before valid frame':'合法帧之前存在噪声或损坏的前导数据',
 'Multiple CRC-valid frame lengths':'存在多个CRC合法的帧长度，无法唯一分帧',
 'no response captured within observation window (not proof of master timeout)':'观测窗口内未捕获应答，不代表真实主站发生超时',
 'Inter-frame idle: incomplete, unsupported or CRC-invalid data':'帧间空闲：数据残缺、功能不支持或CRC校验未通过',
 'Receive buffer limit; raw bytes retained within bounded history':'接收缓冲达到上限；原始数据保留在有界历史中',
 'Idle boundary: incomplete, unsupported or CRC-invalid data':'空闲边界：数据残缺、功能不支持或CRC校验未通过',
 'stopped':'监听已停止','disconnected':'连接已断开',
 'Role transition cancelled old connection':'角色切换已取消旧连接',
 'Monitor connection cancelled':'监听连接已取消',
 'Invalid monitor settings':'监听参数不合法',
 'Monitor requires a passive receive endpoint':'Monitor需要被动接收端点',
 'Monitor cannot send requests':'Monitor只读模式不允许发送请求',
 'Role changed: transaction cancelled':'角色已切换，原事务已取消',
 'Expected decimal integer or 0x-prefixed hexadecimal':'请输入十进制整数或带0x前缀的十六进制整数',
}

def latency_text(value, response=False, compact=False):
    if value is None:return ('无法测量' if compact else '无法准确测量') if response else '—'
    return '<0.01' if 0 < value < .005 else f'{value:.2f}'


REASONS['Host receive batches overlap; USB buffering prevents accurate response timing']='请求与应答接收批次重叠；USB缓冲使上位机无法准确测量响应耗时'


def enum_label(mapping,value):
    return mapping.get(value,'未识别状态')

def enum_value(mapping,label):
    # Accept internal values for existing programmatic integrations, never show them as UI options.
    if label in mapping:return label
    for key,text in mapping.items():
        if label==text:return key
    raise ValueError('请选择有效的筛选项')

def reason_text(text):
    text=str(text or '').strip()
    if not text:return '—'
    if text in REASONS:return REASONS[text]
    for source,target in sorted(REASONS.items(),key=lambda item:len(item[0]),reverse=True):
        text=text.replace(source,target)
    pieces=[]
    for part in text.split(';'):
        part=part.strip()
        if not part:continue
        match=re.fullmatch(r'Exception code (\d+)',part)
        if match:
            n=int(match.group(1));pieces.append(f'Modbus异常码 {n:02X}：{EXCEPTIONS.get(n,"未定义异常")}')
        elif part in REASONS:pieces.append(REASONS[part])
        elif part.startswith("invalid literal for int()") or part.startswith('could not convert string to float'):
            pieces.append('数值格式不正确，请检查十进制或带0x前缀的输入')
        elif re.search(r'[\u4e00-\u9fff]',part):pieces.append(part)
        else:pieces.append('未识别的诊断说明，请核对原始报文')
    return '；'.join(pieces) or '—'

def export_chinese(frames,transactions,csv_mode=True):
    rows=[['记录类型','上位机观测时间','方向／事务状态','站号','功能码','零基地址','数量','完整HEX','长度（字节）','CRC','观测耗时（ms）','说明']]
    for f in frames:
        b=f['raw'];rows.append(['原始帧',datetime.fromtimestamp(f['wall']).isoformat(timespec='milliseconds'),enum_label(DIRECTIONS,f['kind']),b[0] if b else '',f'{b[1]:02X}' if len(b)>1 else '', '', '', b.hex(' ').upper(),len(b),enum_label(CRC_STATES,f['crc_state']),'',reason_text(f['reason'])])
    for t in transactions:
        rows.append(['事务',datetime.fromtimestamp(t['request']['wall']).isoformat(timespec='milliseconds'),enum_label(STATUSES,t['status']),t['sid'],f"{t['fc']:02X}",t['address'],t['quantity'],t['request']['raw'].hex(' ').upper(),len(t['request']['raw']),enum_label(CRC_STATES,t['request']['crc_state']),'' if t['latency_ms'] is None else latency_text(t['latency_ms']),reason_text(t['note'])])
    out=io.StringIO(newline='')
    if csv_mode:csv.writer(out).writerows(rows)
    else:out.write('\n'.join('\t'.join(map(str,row)) for row in rows))
    return out.getvalue()
