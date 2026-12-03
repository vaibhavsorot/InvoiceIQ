import { CircleCheck, CircleX, Clock3, LoaderCircle } from 'lucide-react'

const config: Record<string,{label:string;icon:any;className:string}> = {
  approved:{label:'Approved',icon:CircleCheck,className:'approved'},
  rejected:{label:'Rejected',icon:CircleX,className:'rejected'},
  needs_review:{label:'Needs review',icon:Clock3,className:'review'},
  processing:{label:'Processing',icon:LoaderCircle,className:'processing'},
  processing_failed:{label:'Failed',icon:CircleX,className:'rejected'},
}
export default function StatusBadge({status}:{status:string}) {
  const item=config[status]||{label:status.replaceAll('_',' '),icon:Clock3,className:'review'}
  const Icon=item.icon
  return <span className={`status-badge ${item.className}`}><Icon size={13}/>{item.label}</span>
}
