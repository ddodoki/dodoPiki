# dodoPiki

> Desktop watermark tool with preview & batch processing

> ⚠️ This project was created for personal learning and experimental purposes.  
> Stability, compatibility, and long-term maintenance are not guaranteed.  

Overview

dodoPiki is a local desktop application for applying watermarks to images.
It supports image & text watermarks, EXIF-based metadata overlays, top/bottom bands, placement modes (Random / Fixed / Manual), real-time preview (async rendering), batch processing, presets and history export. Built with PySide6 and Pillow among other libraries.

### Key Features
- Image watermark (single / multi)
- Text watermark (font, size, color, opacity, background)
- EXIF metadata template overlay & metadata logo
- Top / Bottom bands (inside / outside)
- Placement modes: Random / Fixed / Manual (drag to adjust)
- Async preview rendering; overlays draggable in Manual mode
- Presets save/load; history export (CSV)
- Drag & Drop files/folders; duplicate filtering
- Run single (selected image) / Run batch (all)

### Install (from source)
- Recommended: Python 3.10+
- Create/activate virtualenv (recommended)
- Install dependencies:
    pip install -r requirements.txt
- Run:
    python main.py

### Build / Distribution
- Use PyInstaller --onedir to create onedir builds (same distribution style as before).
- When redistributing the built package, include the entire Licenses/ folder, especially Licenses/third_party/.

### Quick Usage
1. Add images
- Drag files/folders into the left image list or click Add Images.
2. Configure watermark
- Image watermark: add watermark image to watermark list → double-click to activate
- Text watermark: enter text and adjust style
- Metadata: write EXIF template; set metadata logo if needed
3. Choose placement mode
- Random, Fixed, or Manual (drag overlays to adjust)
4. Preview & Run
- Preview selected image (auto/manual)
- Run single: process selected image
- Run batch: process full list

### Supported Formats
- Input: JPG, PNG, WEBP, BMP, GIF (HEIC/HEIF not supported by default — convert beforehand)
- Output: JPG, PNG, WEBP

### Notes
- Text and metadata features require fonts in the font/ folder.
- Default output folder is output in the input directory unless a custom output directory is selected.
- Always bundle Licenses/ when distributing binaries to satisfy third-party license obligations.

### License & Copyright
Copyright (c) 2026 ddodoki
Project: https://github.com/ddodoki/dodoPiki

- This project is distributed under the MIT License. See Licenses/LICENSE.txt for full text.
- Third-party licenses are included in Licenses/third_party/ and must accompany any redistribution.
- Included third-party notices (example files in Licenses/third_party/)
    piexif — piexif_LICENSE.txt
    Pillow — Pillow_LICENSE.txt
    PyInstaller — PyInstaller_COPYING.txt
    pyinstaller-hooks-contrib — LICENSE.txt
    Python license text — Python_LICENSE.txt
    pywin32-ctypes — LICENSE.txt
    Qt — Qt_LICENSE.txt
    (See actual files in Licenses/third_party/ for precise license text and attribution.)



# dodoPiki (도도피키)

> 이미지 워터마크 자동 처리 GUI (미리보기 + 일괄 처리)

> ⚠️ 본 프로젝트는 개인 학습 및 실험 목적으로 제작되었습니다.  
> 안정성, 호환성, 장기 유지보수는 보장되지 않습니다.


## 🇰🇷 한국어

### 개요
**dodoPiki** 은(는) 로컬 환경에서 동작하는 이미지 워터마크 도구입니다.  
텍스트 워터마크, 이미지 워터마크, EXIF 기반 메타데이터 오버레이, 상/하단 밴드, 배치(일괄) 처리와 실시간 미리보기(비동기 렌더링)를 지원합니다.  
UI는 **PySide6**, 이미지 처리는 **Pillow** 등 라이브러리를 사용합니다.

### 주요 기능
- 이미지 워터마크 (단일/멀티)
- 텍스트 워터마크 (폰트, 크기, 색상, 불투명도, 배경)
- EXIF 메타데이터 템플릿 오버레이 및 메타데이터 로고
- 상단/하단 밴드 (inside/outside)
- 배치 배치 모드: Random / Fixed / Manual (드래그로 위치 조정)
- 실시간 미리보기(비동기 렌더링), 미리보기에서 오버레이 드래그 가능
- 프리셋 저장/로드, 작업 히스토리(CSV 내보내기)
- Drag & Drop으로 파일/폴더 추가, 중복 자동 필터링
- 단일 파일 실행(Run single) 및 전체 일괄 실행(Run batch)

### 설치 (개발/소스 실행)
1. Python 3.10+ 권장
2. 가상환경 생성 및 활성화 (권장)
3. 의존성 설치:
    pip install -r requirements.txt
4. 소스에서 실행
    python main.py


### 배포 / 빌드
- 기존 배포 방식과 동일하게 PyInstaller --onedir 사용을 권장합니다.
- 빌드 후 배포 시에는 Licenses/ 폴더 전체(특히 Licenses/third_party/ 내부 자료)를 함께 포함해야 합니다.

### 사용법 (간단)
1. 이미지 추가
- 왼쪽의 이미지 리스트 영역에 파일 또는 폴더를 드래그앤드롭하거나 "이미지 추가" 버튼 사용.
2. 워터마크 설정
- 이미지 워터마크: 워터마크 이미지를 워터마크 리스트에 추가 → 더블클릭으로 활성화
- 텍스트 워터마크: 텍스트 입력 후 폰트/크기/색상/투명도 등 설정
- 메타데이터: EXIF 템플릿 작성 및(선택) 메타 로고 설정
3. 배치 모드 선택
- Random: 랜덤 배치
- Fixed: 고정 배치
- Manual: 미리보기에서 드래그로 직접 조정
4. 미리보기 및 실행
- 이미지 선택 → 자동/수동 미리보기 확인
- Run single: 선택 파일만 처리
- Run batch: 리스트 전체 처리

### 지원 형식
- 입력: JPG, PNG, WEBP, BMP, GIF (HEIC/HEIF는 기본적으로 미지원 — 변환 필요)
- 출력: JPG, PNG, WEBP

### 주의사항
- 텍스트 워터마크/메타데이터 기능은 폰트 파일이 font/ 폴더에 있어야 활성화됩니다.
- 원본 보존을 위해 출력 폴더를 기본(원본 폴더 내 output) 대신 사용자 지정 폴더로 설정 권장.
- 배포 시에는 Licenses/ 폴더를 반드시 포함하세요 (서드파티 라이선스 요구).

### 라이선스 & 저작권
Copyright (c) 2026 ddodoki
Project: https://github.com/ddodoki/dodoPiki

- 본 프로젝트의 소스 코드는 MIT License 하에 배포됩니다. (세부조항은 Licenses/LICENSE.txt 참조)
- 배포(바이너리 포함) 시 Licenses/ 폴더 전체를 함께 배포해야 합니다. 특히 Licenses/third_party/ 안의 개별 패키지별 라이선스 파일을 포함해야 합니다.
- 포함된 서드파티 라이센스 (예: Licenses/third_party 폴더)
    piexif (piexif_LICENSE.txt)
    Pillow (Pillow_LICENSE.txt)
    PyInstaller (PyInstaller_COPYING.txt)
    pyinstaller-hooks-contrib (LICENSE.txt)
    Python 런타임 관련 (Python_LICENSE.txt)
    pywin32-ctypes (LICENSE.txt)
    Qt 관련 (Qt_LICENSE.txt)
    (실제 파일은 Licenses/third_party/ 디렉터리 참고)



