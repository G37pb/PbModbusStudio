"""离线报文结构分析，不承担通信核心职责。"""
import re
from core.crc16 import valid,crc16
from core.modbus_rtu import FUNCTIONS,EXCEPTIONS

def hex_bytes(text):
    compact=re.sub(r'\s+','',text)
    if not compact:raise ValueError('请输入 HEX 数据（输入不包含 CRC）')
    if len(compact)%2:raise ValueError('HEX 必须为偶数位，每字节两位')
    if not re.fullmatch('[0-9a-fA-F]+',compact):raise ValueError('仅允许 0..9、A..F 和空白字符')
    return bytes.fromhex(compact)

def analyze_frame(frame,mode='自动识别'):
    b=bytes(frame)
    if not 4<=len(b)<=256:raise ValueError('RTU 完整帧长度应为 4..256 字节')
    fc=b[1];body=b[2:-2];candidates=[]
    def shape(role):
        if fc&128:return role=='响应帧' and len(b)==5
        if fc not in FUNCTIONS:return False
        if fc in (5,6):return len(b)==8 and (fc!=5 or int.from_bytes(b[4:6],'big') in (0,65280))
        if role=='请求帧':
            if len(b)<8:return False
            a=int.from_bytes(b[2:4],'big');n=int.from_bytes(b[4:6],'big')
            limit={1:2000,2:2000,3:125,4:125,15:1968,16:123}[fc]
            if not 1<=n<=limit or a+n>65536:return False
            if fc in (1,2,3,4):return len(b)==8
            size=(n+7)//8 if fc==15 else n*2
            return len(b)==9+size and b[6]==size
        if fc in (15,16):return len(b)==8 and 1<=int.from_bytes(b[4:6],'big')<=(1968 if fc==15 else 123)
        return len(b)>=5 and b[2]==len(b)-5 and b[2]>0 and (fc<3 or b[2]%2==0)
    candidates=[role for role in ('请求帧','响应帧') if shape(role)]
    if mode=='自动识别':
        if len(candidates)!=1:raise ValueError('无法可靠区分请求/响应，请手动选择解析模式' if candidates else '帧结构或长度不合法，请检查报文并手动选择模式')
        mode=candidates[0]
    elif mode not in candidates:raise ValueError('报文结构与所选模式不匹配（长度、数量或字节数无效）')
    rows=[('解析模式',mode),('从机地址',str(b[0])),('功能码',f'0x{fc:02X} · {FUNCTIONS.get(fc&127,"未知功能")}'),('寄存器地址','—'),('读取数量或写入值','—'),('数据长度',f'{len(body)} 字节（功能字段后、CRC 前）'),('数据内容',body.hex(' ').upper())]
    if fc&128:rows.append(('异常码',f'0x{b[2]:02X} · {EXCEPTIONS.get(b[2],"未知异常码")}'))
    elif mode=='请求帧' or fc in (5,6,15,16):
        rows[3]=('寄存器地址',f'0x{int.from_bytes(b[2:4],"big"):04X}（零基）')
        rows[4]=('写入值' if fc in (5,6) else '读取数量' if fc in (1,2,3,4) else '写入数量',str(int.from_bytes(b[4:6],'big')))
        if fc in (15,16) and mode=='请求帧':rows[5]=('数据长度',f'{b[6]} 字节');rows[6]=('数据内容',b[7:-2].hex(' ').upper())
    else:rows[5]=('数据长度',f'{b[2]} 字节');rows[6]=('数据内容',b[3:-2].hex(' ').upper())
    rows.extend([('CRC 校验','正确' if valid(b) else '错误'),('实际 CRC',b[-2:].hex(' ').upper()),('计算 CRC（发送顺序）',crc16(b[:-2]).to_bytes(2,'little').hex(' ').upper()),('帧长度',f'{len(b)} 字节')])
    return rows
