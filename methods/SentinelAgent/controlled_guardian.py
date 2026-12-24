"""Only adapts phase22 Guardian's input location/record extent; scoring source unchanged."""
import pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2];source=ROOT/'methods/SentinelAgent/guardian.py';original=subprocess.check_output(['git','show','7a3a7e0:methods/SentinelAgent/guardian.py'],cwd=ROOT);assert source.read_bytes()==original
text=original.decode();old="ROOT/'runs/sentinelagent-feasibility/records'";new="ROOT/'runs/sentinel-controlled-workflows/records'";assert text.count(old)==1 and text.count('range(10)')==1;text=text.replace(old,new).replace('range(10)','range(4)')
if '--output' in sys.argv:
 out=pathlib.Path(sys.argv[sys.argv.index('--output')+1]);out.mkdir(parents=True,exist_ok=True)
 if (out/'guardian-results.json').exists():raise FileExistsError('Preserve real Guardian results')
 (out/'input-adapted-guardian-source.py').write_text(text)
exec(compile(text,str(source),'exec'),{'__name__':'__main__','__file__':str(source)})
