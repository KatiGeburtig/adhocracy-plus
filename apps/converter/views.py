import os
import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse, FileResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from .services.bim_to_glb import convert_ifc_to_glb
from .services.citygml_to_glb import convert_citygml_to_glb


def index(request):
    return render(request, "converter/index.html")


@csrf_exempt
def upload_file(request):

    if request.method != "POST":
        return HttpResponse(status=405)

    file = request.FILES.get("file")

    if not file:
        return HttpResponse("No file uploaded", status=400)

    filename = file.name
    ext = os.path.splitext(filename)[1].lower()

    upload_dir = os.path.join(settings.MEDIA_ROOT, "upload")
    converted_dir = os.path.join(settings.MEDIA_ROOT, "converted")

    os.makedirs(upload_dir, exist_ok=True)
    os.makedirs(converted_dir, exist_ok=True)

    input_path = os.path.join(upload_dir, filename)

    with open(input_path, "wb+") as dest:
        for chunk in file.chunks():
            dest.write(chunk)

    # IFC conversion
    if ext == ".ifc":
        output_name = filename.replace(".ifc", "_bim.glb")
        output_path = os.path.join(converted_dir, output_name)
        convert_ifc_to_glb(input_path, output_path)

    # CityGML conversion
    elif ext in [".gml", ".citygml"]:
        base = os.path.splitext(filename)[0]
        output_name = f"{base}_city.glb"
        output_path = os.path.join(converted_dir, output_name)
        convert_citygml_to_glb(input_path, output_path)

    else:
        return HttpResponse("Invalid file type. Supported: IFC, GML, CityGML", status=400)

    res = json.dumps({
        "output_name": output_name
    })

    return HttpResponse(res, content_type="application/json")


def download_file(request):
    filename = request.GET.get("filename")
    path = os.path.join(settings.MEDIA_ROOT, "converted", filename)

    if not os.path.exists(path):
        return HttpResponse("File not found", status=404)

    return FileResponse(open(path, "rb"), as_attachment=True)
